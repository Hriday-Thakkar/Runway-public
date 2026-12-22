"""Plan edits that need the planner: skip, move, free slots, glance preview (S4d).

The student is the seeded demo Maya (Mon Nov 30 2026, 9:12 am in Chicago), whose plan is v15.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import DecisionCard, PlanBlock, PlanVersion
from app.pipeline import store
from app.routers.decisions import clock
from tests.api.seeded import Demo, make_demo
from tests.helpers import assert_not_visible, make_client

NOW = datetime(2026, 11, 30, 15, 12, tzinfo=UTC)  # 9:12 am in Chicago


@pytest.fixture
def demo() -> Demo:
    d = make_demo()
    d.app.dependency_overrides[clock] = lambda: NOW
    return d


def versions(d: Demo) -> list[PlanVersion]:
    with Session(d.engine) as db:
        rows = list(db.scalars(select(PlanVersion).order_by(PlanVersion.version_no)))
        db.expunge_all()
        return rows


def rows(d: Demo, version_no: int) -> dict[str, tuple]:
    """A version's blocks by key, every column."""
    with Session(d.engine) as db:
        version = db.scalar(select(PlanVersion).where(PlanVersion.version_no == version_no))
        return {
            r.block_key: (
                r.course_id,
                r.assessment_id,
                r.title,
                r.starts_at,
                r.ends_at,
                r.why_text,
                r.done,
                r.skipped,
            )  # fmt: skip
            for r in db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == version.id))
        }


def week(d: Demo) -> dict:
    return d.maya.get("/api/plan").json()


def a_later_block(d: Demo) -> dict:
    return next(b for b in week(d)["blocks"] if not b["done"] and b["startsAt"] > "2026-12-01")


def dump(d: Demo) -> dict[str, list[tuple]]:
    """Every row of every table, so "nothing was written" means nothing."""
    from sqlalchemy import text

    with d.engine.connect() as conn:
        tables = [
            r[0] for r in conn.execute(text("select name from sqlite_master where type='table'"))
        ]
        return {
            t: sorted(map(repr, conn.execute(text(f'select * from "{t}"')).fetchall()))
            for t in tables
        }


def force_drop(d: Demo, block: dict) -> None:
    """Make the block's assessment due the moment the block ends: no slot is left for a skip."""
    from app.models import Assessment

    row = rows(d, 15)[block["id"]]
    with Session(d.engine) as db, db.begin():
        db.get(Assessment, row[1]).due_at = row[4]


def counts(d: Demo) -> tuple[int, int]:
    with Session(d.engine) as db:
        return (
            db.scalar(select(func.count()).select_from(PlanVersion)),
            db.scalar(select(func.count()).select_from(PlanBlock)),
        )


# --- skip -------------------------------------------------------------------------------------


def test_skip_saves_a_new_version_and_moves_only_that_block(demo):
    block = a_later_block(demo)
    old = rows(demo, 15)
    response = demo.maya.post(f"/api/plan/blocks/{block['id']}/skip")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["planVersion"] == "v16" and body["plan"]["version"] == "v16"
    assert body["plan"]["quietNote"].startswith("Skipped ")
    new = rows(demo, 16)
    assert set(new) == set(old)
    for key in old:  # every other block is field-for-field what v15 had
        if key != block["id"]:
            assert new[key] == old[key], key
    assert (new[block["id"]][3], new[block["id"]][4]) != (old[block["id"]][3], old[block["id"]][4])
    assert new[block["id"]][5] != old[block["id"]][5]  # the "why" now says it was skipped
    assert new[block["id"]][:3] == old[block["id"]][:3]  # same course, assessment, title
    assert [v.version_no for v in versions(demo)][-2:] == [15, 16]
    assert [v.is_current for v in versions(demo)].count(True) == 1
    assert rows(demo, 15) == old  # the old version is untouched


def test_skip_keeps_other_students_done_marks_and_the_snapshot_in_step(demo):
    done_block = next(b for b in week(demo)["blocks"] if b["startsAt"] <= "2026-11-30T23:59")
    assert demo.maya.post(f"/api/plan/blocks/{done_block['id']}/done").status_code == 200
    block = a_later_block(demo)
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200
    assert rows(demo, 16)[done_block["id"]][6] is True
    snap = {b["id"]: b for b in versions(demo)[-1].snapshot["blocks"]}
    assert snap[done_block["id"]]["done"] is True


def test_the_snapshot_and_the_rows_agree_after_a_skip(demo):
    block = a_later_block(demo)
    demo.maya.post(f"/api/plan/blocks/{block['id']}/skip")
    current = versions(demo)[-1]
    from app.engines.plantypes import Plan

    plan = Plan.from_dict(current.snapshot)
    stored = rows(demo, current.version_no)
    assert {b.id for b in plan.blocks} == set(stored)
    for b in plan.blocks:
        assert (b.start, b.end) == (stored[b.id][3], stored[b.id][4])


def test_skip_twice_moves_it_again_but_never_errors(demo):
    block = a_later_block(demo)
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200


def test_skip_refuses_a_done_block_and_changes_nothing(demo):
    block = next(b for b in week(demo)["blocks"] if b["startsAt"] <= "2026-11-30T23:59")
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/done").status_code == 200
    before = counts(demo)
    response = demo.maya.post(f"/api/plan/blocks/{block['id']}/skip")
    assert response.status_code == 409 and response.json()["error"]["code"] == "block_done"
    assert counts(demo) == before


def test_skip_drops_the_session_when_nothing_is_free_and_says_so(demo):
    block = a_later_block(demo)
    force_drop(demo, block)
    response = demo.maya.post(f"/api/plan/blocks/{block['id']}/skip")
    assert response.status_code == 200, response.text
    body = response.json()
    assert block["id"] not in {b["id"] for b in body["plan"]["blocks"]}
    assert (
        "dropped" in body["plan"]["quietNote"]
        and "overdue" not in body["plan"]["quietNote"].lower()
    )
    assert "cut" in (body["plan"]["notEverythingFits"] or {})
    assert block["id"] not in rows(demo, 16)
    # the same call again is the same answer, not an error and not another version
    again = demo.maya.post(f"/api/plan/blocks/{block['id']}/skip")
    assert again.status_code == 200 and versions(demo)[-1].version_no == 16


def test_an_unknown_block_is_404(demo):
    for block_id in ("blk_nope", "x" * 200, "..", "a b"):
        assert demo.maya.post(f"/api/plan/blocks/{block_id}/skip").status_code == 404


def test_skip_makes_a_change_cards_undo_a_409(demo):
    """By design: the plan the card left is gone, so its Undo must not overwrite the new one."""
    card = next(
        c
        for c in demo.maya.get("/api/notifications?tab=needs-you").json()["items"]
        if c["kind"] == "change"
    )
    block = a_later_block(demo)
    demo.maya.post(f"/api/plan/blocks/{block['id']}/skip")
    response = demo.maya.post(f"/api/decisions/{card['id']}/undo")
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_conflict"
    with Session(demo.engine) as db:
        assert (
            db.scalar(select(DecisionCard.state).where(DecisionCard.kind == "change")) == "applied"
        )


# --- move -------------------------------------------------------------------------------------


def a_free_start(demo: Demo, hours: float) -> str:
    slots = demo.maya.get("/api/plan/free-slots?week=2026-12-07").json()["slots"]
    return next(s["startsAt"] for s in slots if s["hours"] >= hours)


def test_move_puts_the_block_where_asked_and_saves_one_version(demo):
    block = a_later_block(demo)
    target = a_free_start(demo, 2.5)
    response = demo.maya.post(f"/api/plan/blocks/{block['id']}/move", json={"startsAt": target})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["planVersion"] == "v16" and body["plan"]["quietNote"].startswith("Moved ")
    stored = rows(demo, 16)[block["id"]]
    assert stored[3].astimezone(UTC) == datetime.fromisoformat(target).astimezone(UTC)
    old = rows(demo, 15)
    assert all(rows(demo, 16)[k] == v for k, v in old.items() if k != block["id"])


def test_moving_to_where_it_already_is_changes_nothing(demo):
    block = a_later_block(demo)
    before = counts(demo)
    response = demo.maya.post(
        f"/api/plan/blocks/{block['id']}/move", json={"startsAt": block["startsAt"]}
    )
    assert response.status_code == 200 and counts(demo) == before


@pytest.mark.parametrize(
    ("startsAt", "word"),
    [
        ("2026-11-30T08:00:00-06:00", "passed"),
        ("2026-12-08T10:07:00-06:00", "quarter hour"),
        ("2026-12-08T03:00:00-06:00", "between"),
        ("2026-12-08T21:00:00-06:00", "between"),
        ("2027-02-01T10:00:00-06:00", "due"),
    ],
)
def test_a_bad_move_is_409_slot_unavailable_with_words_and_nothing_changes(demo, startsAt, word):
    block = a_later_block(demo)
    before = counts(demo)
    response = demo.maya.post(f"/api/plan/blocks/{block['id']}/move", json={"startsAt": startsAt})
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "slot_unavailable" and word in error["message"]
    assert counts(demo) == before


def test_a_move_onto_another_block_is_refused(demo):
    blocks = [b for b in week(demo)["blocks"] if not b["done"] and b["startsAt"] > "2026-12-01"]
    a, other = blocks[0], blocks[1]
    response = demo.maya.post(
        f"/api/plan/blocks/{a['id']}/move", json={"startsAt": other["startsAt"]}
    )
    assert response.status_code == 409 and "overlaps" in response.json()["error"]["message"]


@pytest.mark.parametrize(
    "body",
    [None, {}, {"startsAt": "2026-12-08T10:00:00"}, {"startsAt": "soon"}, {"startsAt": 5},
     {"startsAt": "2026-12-08T10:00:00-06:00", "x": 1}, []],
)  # fmt: skip
def test_a_bad_move_body_is_400(demo, body):
    block = a_later_block(demo)
    response = demo.maya.post(f"/api/plan/blocks/{block['id']}/move", json=body)
    assert response.status_code == 400 and response.json()["error"]["code"] == "validation_failed"


# --- free slots -------------------------------------------------------------------------------


def test_free_slots_have_the_contract_shape_and_never_overlap_the_plan(demo):
    response = demo.maya.get("/api/plan/free-slots")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"weekStart", "slots"} and body["weekStart"] == "2026-11-30"
    blocks = week(demo)["blocks"]
    assert body["slots"]
    for slot in body["slots"]:
        assert set(slot) == {"startsAt", "endsAt", "hours"} and slot["hours"] >= 1
        assert slot["startsAt"] >= "2026-11-30T09:12"
        for b in blocks:
            assert not (b["startsAt"] < slot["endsAt"] and b["endsAt"] > slot["startsAt"])


@pytest.mark.parametrize("week_text", ["nope", "2026-13-40", "x" * 11, "1999-01-01"])
def test_a_bad_week_is_400(demo, week_text):
    response = demo.maya.get(f"/api/plan/free-slots?week={week_text}")
    assert response.status_code == 400 and response.json()["error"]["fields"] == ["week"]


# --- glance preview ---------------------------------------------------------------------------


def test_a_preview_changes_the_lanes_but_never_the_plan(demo):
    real = demo.maya.get("/api/plan/glance?week=2026-12-07").json()
    before = (dump(demo), week(demo))
    response = demo.maya.post(
        "/api/plan/glance/preview",
        # STAT is Strong in the demo now, so the what-if goes the other way
        json={"week": "2026-12-07", "confidenceOverrides": {"STAT": "Needs attention"}},
    )
    assert response.status_code == 200, response.text
    preview = response.json()
    chip = next(c for c in preview["confidenceChips"] if c["classKey"] == "STAT")
    assert chip["label"] == "Needs attention"
    stat = [lane for lane in preview["lanes"] if lane["classKey"] == "STAT"]
    assert stat and all(lane["label"] == "Needs attention" for lane in stat)
    changed = {lane["assessmentId"]: lane for lane in real["lanes"] if lane["classKey"] == "STAT"}
    assert any(
        lane["startsAheadDays"] != changed[lane["assessmentId"]]["startsAheadDays"]
        for lane in stat
        if lane["assessmentId"] in changed
    )
    # nothing was written, and the real glance is exactly what it was
    assert (dump(demo), week(demo)) == before
    assert demo.maya.get("/api/plan/glance?week=2026-12-07").json() == real


def test_a_preview_with_no_overrides_is_the_real_glance(demo):
    real = demo.maya.get("/api/plan/glance?week=2026-12-07").json()
    same = demo.maya.post(
        "/api/plan/glance/preview", json={"week": "2026-12-07", "confidenceOverrides": {}}
    ).json()
    assert same == real


@pytest.mark.parametrize(
    "overrides", [{"NOPE": "Strong"}, {"STAT": "Excellent"}, {"STAT": "strong"}, {"": "Strong"}]
)
def test_a_preview_with_an_unknown_class_or_label_is_400(demo, overrides):
    response = demo.maya.post(
        "/api/plan/glance/preview", json={"week": "2026-12-07", "confidenceOverrides": overrides}
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"] == ["confidenceOverrides"]


@pytest.mark.parametrize(
    "body",
    [None, {}, {"week": "2026-12-07"}, {"week": "2026-12-07", "confidenceOverrides": []},
     {"week": "2026-12-07", "confidenceOverrides": {"STAT": 3}},
     {"week": 5, "confidenceOverrides": {}}],
)  # fmt: skip
def test_a_bad_preview_body_is_400(demo, body):
    assert demo.maya.post("/api/plan/glance/preview", json=body).status_code == 400


# --- access and safety ------------------------------------------------------------------------

WRITES = [
    ("POST", "/api/plan/blocks/{b}/skip", None),
    ("POST", "/api/plan/blocks/{b}/move", {"startsAt": "2026-12-08T10:00:00-06:00"}),
    ("POST", "/api/plan/glance/preview", {"week": "2026-12-07", "confidenceOverrides": {}}),
]


def test_another_student_cannot_touch_these_blocks(demo):
    from app.models import User

    block = a_later_block(demo)
    with Session(demo.engine) as db, db.begin():  # the other student has a plan of their own
        other = db.scalar(select(User).where(User.email == "other@example.com"))
        mine = db.scalar(select(PlanVersion).where(PlanVersion.is_current))
        db.add(
            PlanVersion(
                user_id=other.id, version_no=1, reason="Baseline plan", is_current=True,
                snapshot=mine.snapshot, created_at=NOW,
            )
        )  # fmt: skip
    before = counts(demo)
    for method, path, body in WRITES[:2]:
        assert_not_visible(demo.other, path.format(b=block["id"]), method=method, json=body)
    assert counts(demo) == before and rows(demo, 15) == rows(demo, 15)


def test_roles_and_signing_in(demo):
    block = a_later_block(demo)
    reads = ["/api/plan/free-slots"]
    for client, status in ((demo.supporter, 403), (demo.admin, 403), (demo.anonymous, 401)):
        for method, path, body in WRITES:
            assert client.request(method, path.format(b=block["id"]), json=body).status_code in (
                status, 403 if status == 401 else status,
            )  # fmt: skip
        for path in reads:
            assert client.get(path).status_code == status
    assert versions(demo)[-1].version_no == 15


def test_a_post_without_the_csrf_header_is_rejected(demo):
    block = a_later_block(demo)
    client = make_client(demo.app)
    client.cookies.update(demo.maya.cookies)
    for method, path, body in WRITES:
        response = client.request(method, path.format(b=block["id"]), json=body)
        assert response.status_code == 403 and response.json()["error"]["code"] == "csrf_failed"
    assert versions(demo)[-1].version_no == 15


def test_none_of_it_calls_a_model(demo, monkeypatch):
    from app.ai import llm

    def boom(*args, **kwargs):
        raise AssertionError("a plan edit called a model")

    monkeypatch.setattr(llm.LLMGateway, "generate", boom)
    monkeypatch.setattr(llm.MockProvider, "generate", boom)
    block = a_later_block(demo)
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200
    assert demo.maya.get("/api/plan/free-slots").status_code == 200
    assert demo.maya.post("/api/plan/glance/preview", json=WRITES[2][2]).status_code == 200


def test_a_lost_race_for_the_next_version_is_retried_once_then_a_409(demo, monkeypatch):
    block = a_later_block(demo)
    real = store.copy_version
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise IntegrityError("insert", {}, Exception("UNIQUE user_id, version_no"))
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "copy_version", flaky)
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200
    assert [v.version_no for v in versions(demo)][-2:] == [15, 16]  # one new version

    def always(*args, **kwargs):
        raise IntegrityError("insert", {}, Exception("UNIQUE user_id, version_no"))

    monkeypatch.setattr(store, "copy_version", always)
    before = counts(demo)
    response = demo.maya.post(f"/api/plan/blocks/{a_later_block(demo)['id']}/skip")
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_conflict"
    assert counts(demo) == before


def test_a_plan_that_breaks_a_rule_is_never_saved(demo, monkeypatch):
    """The route re-checks the planner's hard rules, so a buggy edit cannot reach the database."""
    from dataclasses import replace

    from app.engines import planedit

    blocks = [b for b in week(demo)["blocks"] if not b["done"] and b["startsAt"] > "2026-12-01"]
    first = blocks[0]

    def overlapping(plan, block_id, *, now, **_):
        mine = plan.block(block_id)
        other = next(b for b in plan.blocks if b.id != block_id and b.start > now)
        moved = replace(mine, start=other.start, end=other.start + (mine.end - mine.start))
        edited = tuple(
            sorted(
                (moved if b.id == block_id else b for b in plan.blocks),
                key=lambda b: (b.start, b.id),
            )
        )
        return planedit.Edit(replace(plan, blocks=edited), "Skipped x", True, moved.start)

    monkeypatch.setattr(planedit, "skip_block", overlapping)
    before = dump(demo)
    response = demo.maya.post(f"/api/plan/blocks/{first['id']}/skip")
    assert response.status_code == 409 and response.json()["error"]["code"] == "slot_unavailable"
    assert dump(demo) == before


# --- found by the adversarial review ----------------------------------------------------------


def test_skip_and_move_use_the_real_due_date_not_the_plans_old_copy(demo):
    """After an Undo the plan is v14, whose stored copy of Midterm 2's due is Dec 9; the real due
    (the assessment's own) is Dec 11. A skip must not drop time that fits before Dec 11."""
    card = next(
        c
        for c in demo.maya.get("/api/notifications?tab=needs-you").json()["items"]
        if c["kind"] == "change"
    )
    assert demo.maya.post(f"/api/decisions/{card['id']}/undo").status_code == 200
    stat = [b for b in week(demo)["blocks"] if b["classKey"] == "STAT" and not b["done"]]
    block = max(stat, key=lambda b: b["startsAt"])
    # a slot on Dec 10 is after the plan's old due (Dec 9) but before the real one (Dec 11)
    move = demo.maya.post(
        f"/api/plan/blocks/{block['id']}/move", json={"startsAt": "2026-12-10T09:00:00-06:00"}
    )
    assert move.status_code == 200, move.text
    skip = demo.maya.post(f"/api/plan/blocks/{block['id']}/skip")
    assert skip.status_code == 200
    assert "dropped" not in (skip.json()["plan"]["quietNote"] or "")


def test_a_done_mark_saved_between_reading_and_copying_reaches_the_snapshot(demo, monkeypatch):
    """The rows are what the student sees: a mark that lands after the edit read the snapshot is
    in the rows being copied, so the copy's snapshot must say so too."""
    block = a_later_block(demo)
    other = next(b for b in week(demo)["blocks"] if b["id"] != block["id"] and not b["done"])
    real = store.copy_version

    def mark_first(db, user_id, source, **kwargs):
        from app.models import PlanBlock as Row

        row = db.scalar(
            select(Row).where(Row.plan_version_id == source.id, Row.block_key == other["id"])
        )
        row.done = True  # the mark commits in between (rows only)
        db.flush()
        return real(db, user_id, source, **kwargs)

    monkeypatch.setattr(store, "copy_version", mark_first)
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200
    latest = versions(demo)[-1]
    snap = {b["id"]: b for b in latest.snapshot["blocks"]}
    assert rows(demo, latest.version_no)[other["id"]][6] is True
    assert snap[other["id"]]["done"] is True


@pytest.mark.parametrize(
    "starts_at",
    [
        "0001-01-01T00:00:00+14:00", "9999-12-31T23:45:00-12:00", "9999-12-31T20:00:00-06:00",
        "1999-12-31T10:00:00-06:00", "2101-01-01T10:00:00-06:00",
        "2026-W49-3T15:00-06:00", "20261202T150000-0600", "2026-12-02T15:00:00 -06:00",
        "2026-12-02", "2026-12-02T15", "2026-12-02T15:00:00+0600",
    ],
)  # fmt: skip
def test_odd_start_times_are_400_never_500_and_write_nothing(demo, starts_at):
    block = a_later_block(demo)
    before = dump(demo)
    response = demo.maya.post(f"/api/plan/blocks/{block['id']}/move", json={"startsAt": starts_at})
    assert response.status_code == 400, response.text
    assert dump(demo) == before


@pytest.mark.parametrize("snapshot", [[], 5, "text", {"blocks": 3}])
def test_an_unreadable_stored_plan_is_a_409_not_a_500_and_free_slots_say_so(demo, snapshot):
    block = a_later_block(demo)
    with Session(demo.engine) as db, db.begin():
        db.scalar(select(PlanVersion).where(PlanVersion.is_current)).snapshot = snapshot
    for response in (
        demo.maya.post(f"/api/plan/blocks/{block['id']}/skip"),
        demo.maya.post(
            f"/api/plan/blocks/{block['id']}/move", json={"startsAt": "2026-12-08T10:00:00-06:00"}
        ),
        demo.maya.get("/api/plan/free-slots"),
    ):
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "not_restorable"


def test_move_on_a_block_a_skip_dropped_is_404_but_skip_stays_a_no_op(demo):
    block = a_later_block(demo)
    force_drop(demo, block)
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200
    gone = demo.maya.post(
        f"/api/plan/blocks/{block['id']}/move", json={"startsAt": "2026-12-08T10:00:00-06:00"}
    )
    assert gone.status_code == 404
    assert demo.maya.post(f"/api/plan/blocks/{block['id']}/skip").status_code == 200


def test_a_done_mark_is_not_lost_when_a_skip_lands_while_it_is_being_saved(demo, monkeypatch):
    """`done` read v15; a skip saves v16 before `done` writes. The mark must end up on v16."""
    from app.routers import plan as plan_router

    first = next(b for b in week(demo)["blocks"] if b["startsAt"] <= "2026-11-30T23:59")
    later = a_later_block(demo)
    real, state = plan_router.load_student, {"n": 0}

    def load_then_skip(user, db, today):
        data = real(user, db, today)
        state["n"] += 1
        if state["n"] == 1:  # the skip commits right after `done` has read the plan
            assert demo.maya.post(f"/api/plan/blocks/{later['id']}/skip").status_code == 200
        return data

    monkeypatch.setattr(plan_router, "load_student", load_then_skip)
    response = demo.maya.post(f"/api/plan/blocks/{first['id']}/done")
    assert response.status_code == 200 and response.json()["planVersion"] == "v16"
    assert rows(demo, 16)[first["id"]][6] is True
    snap = {b["id"]: b for b in versions(demo)[-1].snapshot["blocks"]}
    assert snap[first["id"]]["done"] is True
    assert rows(demo, 15)[first["id"]][6] is False  # v15 stays as it was
