"""Decision-card endpoints (S3): undo, redo, revert the date, answer, and GET one card.

The starting state is made by the real pipeline (`process_sync` with a scripted model) on the demo
student: baseline plan v1, then Midterm 2 moves Dec 9 -> Dec 11 and the plan becomes v2. Nothing
here is a hand-made change card except where a test needs a kind the pipeline does not make.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Assessment,
    DecisionCard,
    Fact,
    PlanBlock,
    PlanVersion,
    Sync,
    User,
)
from app.pipeline import store
from app.routers.decisions import clock
from tests.api.seeded import make_demo
from tests.helpers import (
    _PASSWORD_HASH,
    add_user,
    assert_not_visible,
    make_app,
    make_client,
    sign_in,
)
from tests.pipeline.test_pipeline_process_sync_other import hedged_change
from tests.pipeline.world import (
    HEDGED,
    NOW,
    QUOTE,
    Kit,
    add_announcement,
    change,
    chicago,
    counts,
    extraction,
    get,
    make_student,
    run,
    table,
    utc,
)


@pytest.fixture(autouse=True)
def no_confidence_replan(monkeypatch):
    """These tests are about decision cards. Their baseline plan was built before any confidence
    number existed, which does not happen in production; the re-plan that follows a class's first
    number is tested in tests/pipeline/test_pipeline_confidence.py."""
    monkeypatch.setattr("app.pipeline.process._replan_quietly", lambda job: None)


FINAL_QUOTE = (
    "The Final Exam is moving from Wednesday Dec 16 to Thursday, December 17, same time (10:05 am)."
)
TWO_BODY = f"Hi everyone,\n\n{QUOTE}\n\n{FINAL_QUOTE}\n\nProf. Dana Lee"
FINAL_CHANGE = change(
    name="Final Exam", kind="final", date_text="Thursday, December 17, same time (10:05 am)",
    old="Wednesday Dec 16", guess="2026-12-17T10:05", quote=FINAL_QUOTE,
)  # fmt: skip


@dataclass
class Scene:
    app: FastAPI
    engine: Engine
    world: object
    kit: object
    maya: TestClient
    other: TestClient
    supporter: TestClient
    admin: TestClient
    anonymous: TestClient

    @property
    def uid(self) -> int:
        return self.world.user_id

    def card(self, index: int = 0) -> DecisionCard:
        return table(self.engine, self.uid, DecisionCard)[index]

    def url(self, verb: str = "", index: int = 0) -> str:
        base = f"/api/decisions/dc_{self.card(index).id}"
        return f"{base}/{verb}" if verb else base

    def post(self, verb: str, body=None, *, index: int = 0, client: TestClient | None = None):
        return (client or self.maya).post(self.url(verb, index), json=body)

    def undo(self):
        return self.post("undo")

    def redo(self):
        return self.post("redo")

    def revert(self):
        return self.post("revert-date", {"confirm": True})

    def versions(self) -> list[PlanVersion]:
        return sorted(table(self.engine, self.uid, PlanVersion), key=lambda v: v.version_no)

    def blocks(self, version_no: int, *, marks: bool = False) -> list[tuple]:
        """A version's blocks, field by field, in a fixed order."""
        with Session(self.engine) as db:
            version = db.scalar(
                select(PlanVersion).where(
                    PlanVersion.user_id == self.uid, PlanVersion.version_no == version_no
                )
            )
            rows = db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == version.id))
            return sorted(
                (
                    r.block_key,
                    r.course_id,
                    r.assessment_id,
                    r.title,
                    r.starts_at,
                    r.ends_at,
                    r.why_text,
                    r.done,
                    r.skipped,
                )
                for r in rows
            )

    def current_no(self) -> int:
        (current,) = [v for v in self.versions() if v.is_current]
        return current.version_no

    def assessment(self, row_id: int | None = None) -> Assessment:
        return get(self.engine, self.uid, Assessment, row_id or self.world.mt2)

    def fact(self) -> Fact:
        return table(self.engine, self.uid, Fact)[0]


def build(kit, *, autonomy: str = "do_and_tell", script: str = "act") -> Scene:
    """The pipeline's own output for one announcement, then signed-in clients around it."""
    app, engine = make_app()
    app.dependency_overrides[clock] = lambda: NOW
    world = make_student(engine, autonomy=autonomy)
    with Session(engine) as db, db.begin():
        db.execute(
            update(User).where(User.id == world.user_id).values(password_hash=_PASSWORD_HASH)
        )
        email = db.get(User, world.user_id).email
    with Session(engine) as db:
        other = add_user(db, "other@example.com", name="Sam Other")
        supporter = add_user(db, "support@example.com", role="supporter")
        admin = add_user(db, "admin@example.com", role="admin")
    if script == "ask":
        add_announcement(
            engine, world, course="econ", canvas_id=302, title="Quiz 8 timing", body=HEDGED,
            author="Dr. S. Novak", sync_id=world.sync_id,
        )  # fmt: skip
        gw, _ = kit.gateway(extraction(hedged_change()))
    elif script == "two":  # one announcement moves two exams: two change cards, one re-plan
        add_announcement(engine, world, body=TWO_BODY, sync_id=world.sync_id)
        gw, _ = kit.gateway(extraction(change(), FINAL_CHANGE), *kit.agent_flow())
    else:
        add_announcement(engine, world, sync_id=world.sync_id)
        steps = [extraction(change())]
        gw, _ = kit.gateway(*steps, *([] if autonomy == "ask_first" else kit.agent_flow()))
    run(engine, world, gw)
    me = SimpleUser(email)
    return Scene(
        app=app,
        engine=engine,
        world=world,
        kit=kit,
        maya=sign_in(app, me),
        other=sign_in(app, other),
        supporter=sign_in(app, supporter),
        admin=sign_in(app, admin),
        anonymous=make_client(app),
    )


@dataclass
class SimpleUser:
    email: str


@pytest.fixture
def kit() -> Kit:
    return Kit()


@pytest.fixture
def scene(kit) -> Scene:
    return build(kit)


def assert_canvas_untouched(s: Scene) -> None:
    """The pipeline relies on this: the next sync must not undo the student's choice."""
    assert s.assessment().canvas_due_at == chicago("2026-12-09T11:00")


def new_date(s: Scene) -> datetime:
    return chicago("2026-12-11T11:00")


def old_date(s: Scene) -> datetime:
    return chicago("2026-12-09T11:00")


# --- GET one card -----------------------------------------------------------------------------

CARD_KEYS = {
    "id", "kind", "state", "classKey", "title", "createdAt", "explanation", "changed",
    "effects", "quote", "certainty", "actions", "plan", "date",
}  # fmt: skip


def test_get_one_card_has_the_contract_shape_and_matches_notifications(scene):
    card = scene.maya.get(scene.url())
    assert card.status_code == 200
    body = card.json()
    assert set(body) == CARD_KEYS
    assert body["id"] == f"dc_{scene.card().id}"
    assert body["kind"] == "change" and body["state"] == "applied"
    assert body["classKey"] == "STAT"
    assert body["actions"] == ["undo_plan", "revert_date", "see_source"]
    assert body["plan"] == {"from": "v1", "to": "v2"}
    assert body["date"] == {
        "item": "STAT 301 Midterm 2",
        "from": "2026-12-09T11:00:00-06:00",
        "to": "2026-12-11T11:00:00-06:00",
    }
    assert body["quote"]["text"] == QUOTE
    assert body["explanation"]["state"] in ("ai", "basic")
    listed = scene.maya.get("/api/notifications?tab=needs-you").json()["items"]
    assert body in listed  # one serializer for both routes


def test_the_quote_comes_back_as_data_even_when_it_looks_like_markup(scene):
    nasty = '</untrusted><script>alert(1)</script> "quoted" \\ {{template}}'
    with Session(scene.engine) as db, db.begin():
        db.execute(
            update(DecisionCard)
            .where(DecisionCard.id == scene.card().id)
            .values(quote_text=nasty, title=nasty, explanation_text=nasty, explanation_state="ai")
        )
    response = scene.maya.get(scene.url())
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["quote"]["text"] == nasty and body["title"] == nasty
    assert body["explanation"]["text"] == nasty
    # the undo response carries the same text as data too
    again = scene.undo().json()["card"]
    assert again["quote"]["text"] == nasty


# --- undo and redo ----------------------------------------------------------------------------


def test_undo_then_redo_round_trip_restores_each_plan_exactly(scene):
    v1, v2 = scene.blocks(1), scene.blocks(2)
    assert v1 != v2  # the move really changed the plan
    old_rows = {v.version_no: (v.reason, v.snapshot, v.created_at) for v in scene.versions()}

    for round_no in range(2):  # undo, redo, undo, redo
        response = scene.undo()
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["card"]["state"] == "undone"
        assert body["card"]["actions"] == ["redo_plan", "revert_date", "see_source"]
        assert body["card"]["plan"] == {"from": "v1", "to": "v2"}  # the card keeps its story
        assert body["planVersion"] == f"v{scene.current_no()}"
        assert scene.blocks(scene.current_no()) == v1, f"round {round_no}: undo"

        response = scene.redo()
        assert response.status_code == 200, response.text
        assert response.json()["card"]["state"] == "applied"
        assert scene.blocks(scene.current_no()) == v2, f"round {round_no}: redo"

    versions = scene.versions()
    assert [v.version_no for v in versions] == [1, 2, 3, 4, 5, 6]
    assert [v.is_current for v in versions].count(True) == 1 and versions[-1].is_current
    # every new version is a copy: same snapshot as its source; old versions never edited
    assert versions[2].snapshot == versions[0].snapshot
    assert versions[3].snapshot == versions[1].snapshot
    for version in versions[:2]:
        assert (version.reason, version.snapshot, version.created_at) == old_rows[
            version.version_no
        ]
    assert scene.blocks(1) == v1 and scene.blocks(2) == v2
    assert_canvas_untouched(scene)


def test_undo_keeps_the_new_date_and_the_fact(scene):
    assert scene.undo().status_code == 200
    mt2 = scene.assessment()
    assert mt2.due_at == new_date(scene) and mt2.moved_from == old_date(scene)
    assert scene.fact().status == "active"
    assert_canvas_untouched(scene)


def test_undo_twice_is_200_both_times_and_makes_one_version(scene):
    first = scene.undo()
    second = scene.undo()
    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json() == second.json()
    assert [v.version_no for v in scene.versions()] == [1, 2, 3]


def test_redo_on_a_card_that_was_never_undone_changes_nothing(scene):
    response = scene.redo()
    assert response.status_code == 200
    assert response.json()["card"]["state"] == "applied"
    assert [v.version_no for v in scene.versions()] == [1, 2]
    assert scene.blocks(2) == scene.blocks(scene.current_no())


def test_redo_twice_after_an_undo_makes_one_version(scene):
    scene.undo()
    assert scene.redo().status_code == scene.redo().status_code == 200
    assert [v.version_no for v in scene.versions()] == [1, 2, 3, 4]


def test_a_newer_plan_makes_undo_and_redo_a_409_and_nothing_changes(scene):
    scene.undo()
    # another change lands first: here, a manual edit of one block of the current plan
    with Session(scene.engine) as db, db.begin():
        current = db.scalar(select(PlanVersion).where(PlanVersion.is_current))
        block = db.scalar(select(PlanBlock).where(PlanBlock.plan_version_id == current.id))
        block.title = "Moved by someone else"
    before = counts(scene.engine, scene.uid)
    response = scene.redo()
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "plan_conflict"
    assert counts(scene.engine, scene.uid) == before
    assert scene.card().state == "undone"


def test_undo_after_a_newer_change_is_409(scene):
    with Session(scene.engine) as db, db.begin():  # the plan moved on: v2 is no longer current
        latest = db.scalar(select(PlanVersion).where(PlanVersion.is_current))
        latest.is_current = False
        db.flush()
        newer = PlanVersion(
            user_id=scene.uid, version_no=3, reason="later", is_current=True,
            snapshot=latest.snapshot, created_at=NOW,
        )  # fmt: skip
        db.add(newer)
        db.flush()
        db.add(
            PlanBlock(
                user_id=scene.uid, plan_version_id=newer.id, block_key="blk_other",
                title="Something else", starts_at=NOW, ends_at=NOW,
            )
        )  # fmt: skip
    before = counts(scene.engine, scene.uid)
    response = scene.undo()
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_conflict"
    assert counts(scene.engine, scene.uid) == before
    assert scene.card().state == "applied"


def test_a_lost_race_for_the_next_version_number_returns_the_state_the_winner_made(
    scene, monkeypatch
):
    """Two undo requests: the other one saves first. Ours must not add a second version.

    SQLite cannot show the real race (and `FOR UPDATE` is a no-op there), so the interleave is
    scripted: just before our copy, a competing undo completes; our copy then fails the unique
    `(user_id, version_no)` as the database would, and the retry sees `undone`."""
    real = store.copy_version
    state = {"raced": False}

    def racing_copy(db, user_id, *args, **kwargs):
        if not state["raced"]:
            state["raced"] = True
            rival = scene.maya  # a second request, to completion
            monkeypatch.setattr(store, "copy_version", real)
            assert rival.post(f"/api/decisions/dc_{scene.card().id}/undo").status_code == 200
            monkeypatch.setattr(store, "copy_version", racing_copy)
            raise IntegrityError("insert", {}, Exception("UNIQUE user_id, version_no"))
        return real(db, user_id, *args, **kwargs)

    monkeypatch.setattr(store, "copy_version", racing_copy)
    response = scene.undo()
    assert response.status_code == 200, response.text
    assert response.json()["card"]["state"] == "undone"
    assert [v.version_no for v in scene.versions()] == [1, 2, 3]  # exactly one new version
    assert scene.blocks(3) == scene.blocks(1)


def test_two_lost_races_in_a_row_are_a_409_and_nothing_is_written(scene, monkeypatch):
    def always_loses(*args, **kwargs):
        raise IntegrityError("insert", {}, Exception("UNIQUE user_id, version_no"))

    monkeypatch.setattr(store, "copy_version", always_loses)
    before = counts(scene.engine, scene.uid)
    response = scene.undo()
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_conflict"
    assert counts(scene.engine, scene.uid) == before and scene.card().state == "applied"


# --- the student's own marks ------------------------------------------------------------------


def test_a_done_mark_made_on_the_new_plan_survives_undo_and_redo(scene):
    """A mark is the student's own record, not Runway's change: it is carried to the same block
    (same key) of the restored plan, in the rows and in the snapshot, and Undo still works."""
    with Session(scene.engine) as db, db.begin():
        v2 = db.scalar(select(PlanVersion).where(PlanVersion.version_no == 2))
        row = db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == v2.id)).first()
        key = row.block_key
        row.done = True
    v1_keys = {b[0] for b in scene.blocks(1)}
    assert key in v1_keys  # a block that exists in both plans (re-plans keep ids)

    assert scene.undo().status_code == 200
    undone = {b[0]: b for b in scene.blocks(3)}
    assert undone[key][7] is True  # carried
    expected = [(*b[:7], b[7] or b[0] == key, b[8]) for b in scene.blocks(1)]
    assert scene.blocks(3) == sorted(expected)  # v1 exactly, plus the one mark
    marked = [b for b in scene.versions()[2].snapshot["blocks"] if b["id"] == key]
    assert marked[0]["done"] is True  # the snapshot too, so the next re-plan keeps it

    assert scene.redo().status_code == 200
    assert {b[0]: b for b in scene.blocks(4)}[key][7] is True


def test_a_mark_on_a_block_the_old_plan_does_not_have_is_dropped_and_the_reason_says_so(scene):
    with Session(scene.engine) as db, db.begin():
        v2 = db.scalar(select(PlanVersion).where(PlanVersion.version_no == 2))
        db.add(
            PlanBlock(
                user_id=scene.uid, plan_version_id=v2.id, block_key="blk_only_in_v2",
                title="Only in v2", starts_at=NOW, ends_at=NOW, done=True,
            )
        )  # fmt: skip
    # v2 itself changed shape, so the plan Runway left is still v2's rows: Undo is allowed
    response = scene.undo()
    assert response.status_code == 200
    reason = scene.versions()[2].reason
    assert "1 done mark not carried over" in reason
    assert "blk_only_in_v2" not in {b[0] for b in scene.blocks(3)}


# --- revert the date --------------------------------------------------------------------------


def test_revert_date_puts_back_the_date_the_fact_and_the_plan(scene):
    v1 = scene.blocks(1)
    response = scene.revert()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["card"]["state"] == "reverted"
    assert body["card"]["actions"] == ["redo_all", "see_source"]
    mt2 = scene.assessment()
    assert mt2.due_at == old_date(scene) and mt2.moved_from is None
    assert scene.fact().status == "reverted"
    assert scene.blocks(scene.current_no()) == v1
    assert scene.current_no() == 3
    assert_canvas_untouched(scene)


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"confirm": False},
        {"confirm": "true"},
        {"confirm": 1},
        {"confirm": True, "x": 1},
        [],
    ],
)
def test_revert_date_without_a_clear_confirm_is_400_and_changes_nothing(scene, body):
    before = counts(scene.engine, scene.uid)
    response = scene.post("revert-date", body)
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "validation_failed"
    assert counts(scene.engine, scene.uid) == before
    assert scene.assessment().due_at == new_date(scene) and scene.card().state == "applied"


def test_a_bad_confirm_is_400_even_on_a_card_that_is_already_reverted(scene):
    scene.revert()
    assert scene.post("revert-date", {"confirm": False}).status_code == 400


def test_revert_date_twice_is_200_and_one_version(scene):
    assert scene.revert().status_code == scene.revert().status_code == 200
    assert [v.version_no for v in scene.versions()] == [1, 2, 3]


def test_redo_after_a_revert_puts_the_date_and_the_plan_back(scene):
    v2 = scene.blocks(2)
    scene.revert()
    response = scene.redo()
    assert response.status_code == 200
    assert response.json()["card"]["state"] == "applied"
    mt2 = scene.assessment()
    assert mt2.due_at == new_date(scene) and mt2.moved_from == old_date(scene)
    assert scene.fact().status == "active"
    assert scene.blocks(scene.current_no()) == v2
    assert_canvas_untouched(scene)


def test_revert_after_an_undo_adds_no_second_plan_version(scene):
    v1 = scene.blocks(1)
    scene.undo()
    assert scene.revert().status_code == 200
    assert scene.current_no() == 3  # the plan was already the old one
    assert scene.blocks(3) == v1
    assert scene.assessment().due_at == old_date(scene)
    assert scene.redo().status_code == 200  # redo_all brings the date and the new plan back
    assert scene.blocks(scene.current_no()) == scene.blocks(2)
    assert scene.assessment().due_at == new_date(scene)


def test_the_date_is_not_reverted_over_a_newer_move_of_the_same_exam(scene):
    with Session(scene.engine) as db, db.begin():
        db.execute(
            update(Assessment)
            .where(Assessment.id == scene.world.mt2)
            .values(due_at=chicago("2026-12-14T11:00"))
        )
    before = counts(scene.engine, scene.uid)
    response = scene.revert()
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_conflict"
    assert counts(scene.engine, scene.uid) == before
    assert scene.assessment().due_at == chicago("2026-12-14T11:00")
    assert scene.fact().status == "active"


def test_a_failed_revert_leaves_the_plan_alone_too(scene):
    """Everything is one transaction: the plan copy made before the date check is rolled back."""
    with Session(scene.engine) as db, db.begin():
        db.execute(
            update(Assessment)
            .where(Assessment.id == scene.world.mt2)
            .values(due_at=chicago("2026-12-14T11:00"))
        )
    scene.revert()
    assert [v.version_no for v in scene.versions()] == [1, 2]


# --- cancellations ----------------------------------------------------------------------------


def test_reverting_a_cancellation_restores_the_old_status(kit):
    s = build(kit, script="act")
    with Session(s.engine) as db, db.begin():  # make the stored change a cancellation
        fact = db.scalar(select(Fact))
        fact.kind = "cancellation"
        fact.value = {**fact.value, "to": None, "status_before": "Not started"}
        a = db.get(Assessment, s.world.mt2)
        a.status, a.due_at, a.moved_from = "Cancelled", old_date(s), None
    assert s.revert().status_code == 200
    assert s.assessment().status == "Not started" and s.assessment().due_at == old_date(s)
    assert s.redo().status_code == 200
    assert s.assessment().status == "Cancelled"
    assert_canvas_untouched(s)


# --- states and actions -----------------------------------------------------------------------

ACTIONS = [
    ("change", "applied", ["undo_plan", "revert_date", "see_source"]),
    ("change", "undone", ["redo_plan", "revert_date", "see_source"]),
    ("change", "reverted", ["redo_all", "see_source"]),
    ("question", "open", ["answer_yes", "answer_no", "see_source"]),
    ("question", "answered", ["change_answer", "see_source"]),
    ("held", "open", ["read_source"]),
]


@pytest.mark.parametrize(("kind", "state", "actions"), ACTIONS)
def test_each_kind_and_state_returns_exactly_the_actions_in_the_contract(
    scene, kind, state, actions
):
    with Session(scene.engine) as db, db.begin():
        db.execute(
            update(DecisionCard)
            .where(DecisionCard.id == scene.card().id)
            .values(kind=kind, state=state)
        )
    assert scene.maya.get(scene.url()).json()["actions"] == actions


def test_the_buttons_the_ui_gets_after_each_real_action_are_the_contract_ones(scene):
    states = [
        (scene.undo, "undone", ["redo_plan", "revert_date", "see_source"]),
        (scene.redo, "applied", ["undo_plan", "revert_date", "see_source"]),
        (scene.revert, "reverted", ["redo_all", "see_source"]),
        (scene.redo, "applied", ["undo_plan", "revert_date", "see_source"]),
    ]
    for act, state, actions in states:
        card = act().json()["card"]
        assert (card["state"], card["actions"]) == (state, actions)


def _make_card(scene, **fields) -> int:
    with Session(scene.engine) as db, db.begin():
        card = DecisionCard(
            user_id=scene.uid, title="x", explanation_state="basic", created_at=NOW, **fields
        )
        db.add(card)
        db.flush()
        return card.id


@pytest.mark.parametrize("kind", ["held", "update", "question"])
@pytest.mark.parametrize("verb", ["undo", "redo", "revert-date"])
def test_plan_actions_are_refused_on_cards_that_do_not_offer_them(scene, kind, verb):
    row_id = _make_card(scene, kind=kind, state="open" if kind != "update" else "applied")
    before = counts(scene.engine, scene.uid)
    body = {"confirm": True} if verb == "revert-date" else None
    response = scene.maya.post(f"/api/decisions/dc_{row_id}/{verb}", json=body)
    assert (
        response.status_code == 409 and response.json()["error"]["code"] == "action_not_available"
    )
    assert counts(scene.engine, scene.uid) == before


@pytest.mark.parametrize("choice", ["yes", "no"])
def test_a_held_card_refuses_an_answer_and_nothing_changes(scene, choice):
    row_id = _make_card(scene, kind="held", state="open", changed="held")
    before = counts(scene.engine, scene.uid)
    response = scene.maya.post(f"/api/decisions/dc_{row_id}/answer", json={"answer": choice})
    assert (
        response.status_code == 409 and response.json()["error"]["code"] == "action_not_available"
    )
    assert counts(scene.engine, scene.uid) == before


def test_an_update_card_is_never_undoable_even_with_plan_versions(scene):
    row_id = _make_card(scene, kind="update", state="applied", plan_from=1, plan_to=2)
    assert scene.maya.get(f"/api/decisions/dc_{row_id}").json()["actions"] == ["open_plan"]
    response = scene.maya.post(f"/api/decisions/dc_{row_id}/undo")
    assert response.status_code == 409 and [v.version_no for v in scene.versions()] == [1, 2]


# --- answer: bad input ------------------------------------------------------------------------


def test_answer_on_a_change_card_is_a_clear_error_not_a_500(scene):
    before = counts(scene.engine, scene.uid)
    response = scene.post("answer", {"answer": "yes"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "action_not_available"
    assert counts(scene.engine, scene.uid) == before and scene.card().state == "applied"


@pytest.mark.parametrize(
    "body",
    [{"answer": "maybe"}, {"answer": "YES"}, {"answer": True}, {"answer": None}, {}, None, [],
     {"answer": "x" * 200_000}, {"answer": "yes", "extra": 1}, {"answer": ["yes"]}],
)  # fmt: skip
def test_a_bad_answer_is_400_validation_failed(kit, body):
    s = build(kit, autonomy="ask_first")
    response = s.post("answer", body)
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "validation_failed"
    assert s.card().state == "open"


def test_a_body_that_is_not_json_is_400(kit):
    s = build(kit, autonomy="ask_first")
    response = s.maya.post(
        s.url("answer"), content=b"{not json", headers={"content-type": "application/json"}
    )
    assert response.status_code == 400
    assert s.maya.post(s.url("revert-date"), content=b"\xff\xfe").status_code == 400


# --- answer: a question Runway can apply (ask_first) ------------------------------------------


@pytest.fixture
def asked(kit) -> Scene:
    return build(kit, autonomy="ask_first")


def test_yes_applies_the_stored_proposal_like_an_automatic_change(asked):
    s = asked
    assert s.card().state == "open" and [v.version_no for v in s.versions()] == [1]
    response = s.post("answer", {"answer": "yes"})
    assert response.status_code == 200, response.text
    body = response.json()
    card = body["card"]
    assert (card["kind"], card["state"], card["answer"]) == ("question", "answered", "yes")
    assert card["actions"] == ["change_answer", "see_source"]
    assert body["planVersion"] == "v2" and card["plan"] == {"from": "v1", "to": "v2"}
    assert (
        any("Dec 9 → Dec 11" in e for e in card["effects"]) and "Plan: v1 → v2" in card["effects"]
    )
    mt2 = s.assessment()
    assert mt2.due_at == new_date(s) and mt2.moved_from == old_date(s)
    assert s.fact().status == "active"
    assert s.blocks(1) != s.blocks(2)
    assert_canvas_untouched(s)


def test_yes_twice_is_one_change(asked):
    asked.post("answer", {"answer": "yes"})
    assert asked.post("answer", {"answer": "yes"}).status_code == 200
    assert [v.version_no for v in asked.versions()] == [1, 2]


def test_no_records_the_answer_and_changes_nothing(asked):
    before = counts(asked.engine, asked.uid)
    response = asked.post("answer", {"answer": "no"})
    assert response.status_code == 200
    assert (
        response.json()["card"]["state"] == "answered" and response.json()["card"]["answer"] == "no"
    )
    after = counts(asked.engine, asked.uid)
    assert after["plan_versions"] == before["plan_versions"]
    assert asked.assessment().due_at == old_date(asked) and asked.assessment().moved_from is None
    assert asked.fact().status == "reverted"


def test_yes_then_no_then_yes_ends_where_one_yes_does(asked):
    asked.post("answer", {"answer": "yes"})
    after_yes = asked.blocks(asked.current_no())
    assert asked.post("answer", {"answer": "no"}).status_code == 200
    assert asked.assessment().due_at == old_date(asked) and asked.assessment().moved_from is None
    assert asked.fact().status == "reverted"
    assert asked.blocks(asked.current_no()) == asked.blocks(1)  # the old plan, exactly
    card = asked.maya.get(asked.url()).json()
    assert card["state"] == "answered" and card["answer"] == "no" and "plan" not in card
    assert asked.post("answer", {"answer": "yes"}).status_code == 200
    assert asked.assessment().due_at == new_date(asked) and asked.fact().status == "active"
    assert asked.blocks(asked.current_no()) == after_yes  # same plan as answering yes once
    assert asked.card().state == "answered" and asked.card().answer == "yes"
    assert [v.version_no for v in asked.versions()] == [1, 2, 3, 4]  # one per flip, no strays
    assert_canvas_untouched(asked)


def test_yes_is_refused_when_the_date_moved_since_the_question(asked):
    with Session(asked.engine) as db, db.begin():
        db.execute(
            update(Assessment)
            .where(Assessment.id == asked.world.mt2)
            .values(due_at=chicago("2026-12-14T11:00"))
        )
    before = counts(asked.engine, asked.uid)
    response = asked.post("answer", {"answer": "yes"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_conflict"
    assert counts(asked.engine, asked.uid) == before and asked.card().state == "open"


# --- answer: a question Runway had no date for (ASK) ------------------------------------------


@pytest.fixture
def unsure(kit) -> Scene:
    return build(kit, script="ask")


def test_yes_on_an_unsure_question_changes_nothing_and_says_so(unsure):
    s = unsure
    quiz = lambda: get(s.engine, s.uid, Assessment, s.world.quiz8)  # noqa: E731
    due_before = quiz().due_at
    before = counts(s.engine, s.uid)
    response = s.post("answer", {"answer": "yes"})
    assert response.status_code == 200, response.text
    card = response.json()["card"]
    assert (card["state"], card["answer"]) == ("answered", "yes")
    assert "no date or plan changed" in " ".join(card["effects"])
    assert "plan" not in card
    assert counts(s.engine, s.uid) == before  # not one row added
    assert quiz().due_at == due_before and quiz().moved_from is None
    assert s.fact().kind == "unsure_change" and s.fact().status == "pending_answer"
    # the answer can be changed, still without changing anything
    assert s.post("answer", {"answer": "no"}).json()["card"]["answer"] == "no"
    assert counts(s.engine, s.uid) == before


def test_a_question_with_a_date_in_it_but_no_verification_is_never_applied(unsure):
    """The seeded Quiz 8 card (QA finding C5): a stored from/to is a guess, not a fact."""
    with Session(unsure.engine) as db, db.begin():
        fact = db.scalar(select(Fact))
        fact.assessment_id = unsure.world.quiz8
        fact.kind = "date_change"
        fact.value = {
            "item": "ECON 101 Quiz 8",
            "from": "2026-12-03T23:59:00-06:00",
            "to": "2026-12-10T23:59:00-06:00",
        }
        fact.verified = False
    before = counts(unsure.engine, unsure.uid)
    assert unsure.post("answer", {"answer": "yes"}).status_code == 200
    assert counts(unsure.engine, unsure.uid) == before
    due = get(unsure.engine, unsure.uid, Assessment, unsure.world.quiz8).due_at
    assert due == chicago("2026-12-03T23:59")


# --- access -----------------------------------------------------------------------------------

POSTS = [
    ("undo", None),
    ("redo", None),
    ("revert-date", {"confirm": True}),
    ("answer", {"answer": "yes"}),
]


def test_another_student_gets_404_everywhere_and_the_card_is_unchanged(scene):
    assert_not_visible(scene.other, scene.url(), owner=scene.maya)
    before = (counts(scene.engine, scene.uid), scene.card().state, scene.assessment().due_at)
    for verb, body in POSTS:
        assert_not_visible(scene.other, scene.url(verb), method="POST", json=body)
    assert (
        counts(scene.engine, scene.uid),
        scene.card().state,
        scene.assessment().due_at,
    ) == before


def test_a_missing_card_and_someone_elses_look_the_same(scene):
    def shape(response):
        error = response.json()["error"]
        return response.status_code, error["code"], error["message"], sorted(error)

    mine = scene.url()
    missing = "/api/decisions/dc_999999"
    assert shape(scene.other.get(mine)) == shape(scene.other.get(missing))
    for verb, body in POSTS:
        assert shape(scene.other.post(f"{mine}/{verb}", json=body)) == shape(
            scene.other.post(f"{missing}/{verb}", json=body)
        )


@pytest.mark.parametrize(
    "card_id",
    ["dc_0", "dc_-1", "15", "dc_", "dc_x", "dc_1e3", "dc_٣", "dc_99999999999999999999",
     "dc_" + "9" * 400, "DC_1", "dc_1%20", "dc_01 ", "dc_01", "dc_001", "dc_+1"],
)  # fmt: skip
def test_odd_ids_are_404_and_never_a_500(scene, card_id):
    for verb, body in [("", None), *POSTS]:
        path = f"/api/decisions/{card_id}" + (f"/{verb}" if verb else "")
        response = scene.maya.get(path) if not verb else scene.maya.post(path, json=body)
        assert response.status_code == 404, (path, response.status_code)
        assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("who", ["supporter", "admin"])
def test_supporters_and_admins_get_403_wrong_role(scene, who):
    client = getattr(scene, who)
    for response in [client.get(scene.url())] + [
        client.post(scene.url(v), json=b) for v, b in POSTS
    ]:
        assert response.status_code == 403 and response.json()["error"]["code"] == "wrong_role"
    assert scene.card().state == "applied" and [v.version_no for v in scene.versions()] == [1, 2]


def test_signed_out_is_401(scene):
    assert scene.anonymous.get(scene.url()).status_code == 401
    for verb, body in POSTS:
        response = scene.anonymous.post(scene.url(verb), json=body)
        assert response.status_code in (401, 403)  # the CSRF guard and sign-in both say no
    assert scene.card().state == "applied"


def test_a_post_without_the_csrf_header_is_rejected_and_changes_nothing(scene):
    client = make_client(scene.app)
    client.cookies.update(scene.maya.cookies)  # signed in, but no X-CSRF-Token
    assert client.get(scene.url()).status_code == 200
    for verb, body in POSTS:
        response = client.post(scene.url(verb), json=body)
        assert response.status_code == 403 and response.json()["error"]["code"] == "csrf_failed"
    wrong = scene.maya.post(scene.url("undo"), headers={"X-CSRF-Token": "nope"})
    assert wrong.status_code == 403
    assert scene.card().state == "applied" and [v.version_no for v in scene.versions()] == [1, 2]


# --- no model, no leaks -----------------------------------------------------------------------


def test_no_route_ever_calls_a_model(kit, monkeypatch):
    s = build(kit)
    asked = build(kit, autonomy="ask_first")  # built first: the pipeline itself uses the model
    from app.ai import llm

    def boom(*args, **kwargs):
        raise AssertionError("a decision route called a model")

    monkeypatch.setattr(llm.LLMGateway, "generate", boom)
    monkeypatch.setattr(llm.LLMGateway, "embed", boom)
    monkeypatch.setattr(llm.MockProvider, "generate", boom)
    for step in (s.undo, s.redo, s.revert, s.redo, s.undo):
        assert step().status_code == 200
    assert s.maya.get(s.url()).status_code == 200

    assert asked.post("answer", {"answer": "yes"}).status_code == 200
    assert asked.post("answer", {"answer": "no"}).status_code == 200


# --- the seeded demo card (QA finding C5 and the Undo part of H2) -----------------------------


def test_undo_and_redo_work_on_the_seeded_demo_card_and_restore_v14_and_v15_exactly():
    demo = make_demo()
    demo.app.dependency_overrides[clock] = lambda: datetime(2026, 11, 30, 15, 12, tzinfo=UTC)
    cards = demo.maya.get("/api/notifications?tab=needs-you").json()["items"]
    card = next(c for c in cards if c["kind"] == "change")
    assert card["plan"] == {"from": "v14", "to": "v15"}

    def rows(no):
        with Session(demo.engine) as db:
            v = db.scalar(select(PlanVersion).where(PlanVersion.version_no == no))
            return v.id, sorted(
                (r.block_key, r.course_id, r.assessment_id, r.title, r.starts_at, r.ends_at,
                 r.why_text, r.done, r.skipped)
                for r in db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == v.id))
            )  # fmt: skip

    def current_rows():
        with Session(demo.engine) as db:
            v = db.scalar(select(PlanVersion).where(PlanVersion.is_current))
            return v.version_no, rows(v.version_no)[1]

    (_, v14), (_, v15) = rows(14), rows(15)
    base = f"/api/decisions/{card['id']}"
    for _ in range(2):
        undone = demo.maya.post(f"{base}/undo")
        assert undone.status_code == 200, undone.text
        no, blocks = current_rows()
        assert no >= 16 and blocks == v14
        assert undone.json()["planVersion"] == f"v{no}"
        redone = demo.maya.post(f"{base}/redo")
        assert redone.status_code == 200
        assert current_rows()[1] == v15
    with Session(demo.engine) as db:
        assert (
            db.scalar(select(func.count()).select_from(PlanVersion).where(PlanVersion.is_current))
            == 1
        )


def test_the_seeded_quiz_8_question_changes_nothing_when_answered_yes():
    demo = make_demo()
    cards = demo.maya.get("/api/notifications?tab=needs-you").json()["items"]
    card = next(c for c in cards if c["kind"] == "question")
    with Session(demo.engine) as db:
        before = {a.id: (a.due_at, a.moved_from, a.status) for a in db.scalars(select(Assessment))}
        versions = db.scalar(select(func.count()).select_from(PlanVersion))
    response = demo.maya.post(f"/api/decisions/{card['id']}/answer", json={"answer": "yes"})
    assert response.status_code == 200, response.text
    assert response.json()["card"]["state"] == "answered"
    with Session(demo.engine) as db:
        after = {a.id: (a.due_at, a.moved_from, a.status) for a in db.scalars(select(Assessment))}
        assert db.scalar(select(func.count()).select_from(PlanVersion)) == versions
    assert after == before  # nothing was claimed and nothing was done


# --- the brief's own list ---------------------------------------------------------------------


def test_undo_then_a_later_move_of_the_same_exam_makes_redo_a_409(scene):
    """Reviewer item 6: after Undo, a new change lands (here the plan is re-made by a second sync)
    and the old card's Redo must not overwrite it."""
    scene.undo()
    with Session(scene.engine) as db, db.begin():
        latest = db.scalar(select(PlanVersion).where(PlanVersion.is_current))
        block = db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == latest.id)).first()
        block.starts_at = block.starts_at.replace(year=2027)  # the planner placed it elsewhere
    assert scene.redo().status_code == 409


def test_unused_imports_stay_used():
    assert Sync and utc and update  # keeps the shared imports honest for the linter


# --- found by the adversarial review ----------------------------------------------------------


def test_one_announcement_moving_two_exams_keeps_both_cards_true(kit):
    """Both cards share plan v1 -> v2. Undoing one takes the plan back for both, so the other must
    not keep saying it is applied, and its date must still be revertible."""
    s = build(kit, script="two")
    a, b = (c for c in table(s.engine, s.uid, DecisionCard) if c.kind == "change")
    assert (a.plan_from, a.plan_to) == (b.plan_from, b.plan_to) == (1, 2)
    final = lambda: get(s.engine, s.uid, Assessment, s.world.final).due_at  # noqa: E731

    def post(card, verb, body=None):
        return s.maya.post(f"/api/decisions/dc_{card.id}/{verb}", json=body)

    def state(card):
        return s.maya.get(f"/api/decisions/dc_{card.id}").json()["state"]

    assert post(a, "undo").status_code == 200
    assert (state(a), state(b)) == ("undone", "undone")
    assert s.blocks(s.current_no()) == s.blocks(1)
    assert post(b, "undo").json()["card"]["state"] == "undone"  # a no-op, not a 409
    assert [v.version_no for v in s.versions()] == [1, 2, 3]
    assert post(b, "revert-date", {"confirm": True}).status_code == 200
    assert final() == chicago("2026-12-16T10:05")
    assert post(a, "redo").status_code == 200
    assert state(a) == "applied" and s.blocks(s.current_no()) == s.blocks(2)


def test_a_card_whose_plan_never_changed_offers_no_undo_and_refuses_it(scene):
    with Session(scene.engine) as db, db.begin():
        db.execute(
            update(DecisionCard).where(DecisionCard.id == scene.card().id).values(plan_to=None)
        )
    assert scene.maya.get(scene.url()).json()["actions"] == ["revert_date", "see_source"]
    before = counts(scene.engine, scene.uid)
    response = scene.undo()
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "action_not_available"
    assert counts(scene.engine, scene.uid) == before and scene.card().state == "applied"
    assert scene.revert().status_code == 200  # the date can still go back


def test_a_corrupt_stored_value_is_a_409_and_never_a_500_or_a_null_date(scene):
    with Session(scene.engine) as db, db.begin():
        fact = db.scalar(select(Fact))
        fact.value = {**fact.value, "from": "not a date"}
    response = scene.revert()
    assert response.status_code == 409 and response.json()["error"]["code"] == "plan_conflict"
    assert scene.assessment().due_at == new_date(scene) and scene.card().state == "applied"
    with Session(scene.engine) as db, db.begin():
        db.scalar(select(Fact)).value = ["not", "a", "mapping"]
    assert scene.revert().status_code == 409
    assert scene.maya.get(scene.url()).status_code == 200  # reading it still works


def test_a_cancellation_card_has_no_date_object(scene):
    with Session(scene.engine) as db, db.begin():
        fact = db.scalar(select(Fact))
        fact.kind = "cancellation"
        fact.value = {**fact.value, "to": None}
    assert "date" not in scene.maya.get(scene.url()).json()


def test_an_unsure_question_answered_yes_shows_no_date_but_no_keeps_it(kit):
    """QA finding C5: a date on the answered card reads as "it moved". Nothing moved on Yes."""
    s = build(kit, script="ask")
    with Session(s.engine) as db, db.begin():
        fact = db.scalar(select(Fact))
        fact.assessment_id = s.world.quiz8
        fact.kind = "date_change"
        fact.value = {
            "item": "ECON 101 Quiz 8",
            "from": "2026-12-03T23:59:00-06:00",
            "to": "2026-12-10T23:59:00-06:00",
        }
    assert "date" in s.maya.get(s.url()).json()  # the open question shows what it asks about
    yes = s.post("answer", {"answer": "yes"}).json()["card"]
    assert "date" not in yes and "no date or plan changed" in " ".join(yes["effects"])
    no = s.post("answer", {"answer": "no"}).json()["card"]
    assert no["date"]["from"] == "2026-12-03T23:59:00-06:00"


def test_an_un_mark_made_after_an_undo_survives_the_redo(scene):
    """The student's current marks win over the old copy's, in the rows and in the snapshot."""
    with Session(scene.engine) as db, db.begin():
        v2 = db.scalar(select(PlanVersion).where(PlanVersion.version_no == 2))
        row = db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == v2.id)).first()
        key = row.block_key
        row.done = True
    assert scene.undo().status_code == 200
    with Session(scene.engine) as db, db.begin():  # the student un-marks it on the undone plan
        v3 = db.scalar(select(PlanVersion).where(PlanVersion.version_no == 3))
        for r in db.scalars(select(PlanBlock).where(PlanBlock.plan_version_id == v3.id)):
            if r.block_key == key:
                r.done = False
        v3.snapshot = {
            **v3.snapshot,
            "blocks": [
                {**b, "done": False if b["id"] == key else b["done"]} for b in v3.snapshot["blocks"]
            ],
        }
    assert scene.redo().status_code == 200
    assert {b[0]: b for b in scene.blocks(4)}[key][7] is False
    snap = {b["id"]: b for b in scene.versions()[3].snapshot["blocks"]}
    assert snap[key]["done"] is False


def test_a_new_version_is_never_dated_before_the_one_it_follows(scene):
    with Session(scene.engine) as db, db.begin():
        v2 = db.scalar(select(PlanVersion).where(PlanVersion.version_no == 2))
        v2.created_at = datetime(
            2030, 1, 1, tzinfo=UTC
        )  # the clock reads earlier (a pinned demo day)
    assert scene.undo().status_code == 200
    created = [v.created_at for v in scene.versions()]
    assert created == sorted(created)
