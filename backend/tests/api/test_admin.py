"""The admin APIs (B3): who may call them, and that no student is named."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.builders.admin import HASH_LENGTH, percentile, student_hash, tokens_words
from app.models import AgentRun, AgentStep, Fact, User
from app.routers import admin as admin_router
from tests.api.seeded import DEMO_TODAY, Demo, make_demo
from tests.helpers import add_user, make_app, sign_in
from tests.ts_contract import check


@pytest.fixture
def demo() -> Demo:
    return make_demo()


# --- The hashed student id -----------------------------------------------------------------


def test_student_hash_is_short_stable_and_hex():
    label = student_hash(7, "key")
    assert label == student_hash(7, "key")
    assert len(label) == HASH_LENGTH
    int(label, 16)


def test_student_hash_differs_by_student_and_by_key():
    assert student_hash(1, "key") != student_hash(2, "key")
    assert student_hash(1, "key") != student_hash(1, "other")
    assert student_hash(1) == student_hash(1, "")  # no key: the built-in value


def test_student_hash_does_not_contain_the_id():
    assert str(12345) not in student_hash(12345, "key")


def test_settings_read_the_hash_key():
    from app.config import Settings

    assert Settings.from_env({"RUNWAY_ID_HASH_KEY": " s3cret "}).id_hash_key == "s3cret"
    assert Settings.from_env({}).id_hash_key == ""
    assert "s3cret" not in repr(Settings(id_hash_key="s3cret"))


# --- Role checks: every admin route, whatever it is --------------------------------------


def admin_paths() -> list[tuple[str, str]]:
    """(method, path with an example id) for every route on the admin router."""
    found = []
    for route in admin_router.router.routes:
        path = "/api" + route.path.replace("{item_id}", "1").replace("{run_id}", "1")
        found.extend((method, path) for method in sorted(route.methods - {"HEAD", "OPTIONS"}))
    return found


def test_the_admin_router_is_registered():
    from app.main import ROUTERS

    assert admin_router.router in ROUTERS


def test_every_admin_route_refuses_everyone_but_admins(demo: Demo):
    for method, path in admin_paths():
        for who, status, code in (
            (demo.anonymous, 401, "not_signed_in"),
            (demo.maya, 403, "wrong_role"),
            (demo.supporter, 403, "wrong_role"),
        ):
            response = who.request(method, path)
            assert response.status_code == status, (method, path, response.text)
            assert response.json()["error"]["code"] == code


def test_no_admin_route_takes_a_student_name_or_email_in_the_path():
    for _, path in admin_paths():
        assert "{email}" not in path and "{name}" not in path


# --- Runs, traces and stats ----------------------------------------------------------------

NOON = datetime(DEMO_TODAY.year, DEMO_TODAY.month, DEMO_TODAY.day, 12, tzinfo=UTC)


def maya_id(demo: Demo) -> int:
    with Session(demo.engine) as db:
        return db.scalar(select(User.id).where(User.role == "student", User.name == "Maya Okafor"))


def add_run(demo: Demo, **fields) -> int:
    fields.setdefault("user_id", maya_id(demo))
    fields.setdefault("trigger", "sync")
    fields.setdefault("started_at", NOON)
    with Session(demo.engine) as db:
        run = AgentRun(**fields)
        db.add(run)
        db.commit()
        return run.id


def add_step(demo: Demo, run_id: int, n: int, kind: str, name: str, i: str, o: str) -> None:
    with Session(demo.engine) as db:
        run = db.get(AgentRun, run_id)
        db.add(
            AgentStep(
                user_id=run.user_id,
                run_id=run_id,
                n=n,
                kind=kind,
                name=name,
                input_summary=i,
                output_summary=o,
            )
        )
        db.commit()


def add_held_fact(demo: Demo, created_at: datetime = NOON) -> None:
    with Session(demo.engine) as db:
        db.add(
            Fact(
                user_id=maya_id(demo),
                kind="date",
                status="held",
                held_reason="asked Runway to change the plan",
                created_at=created_at,
            )
        )
        db.commit()


def test_unit_percentile_and_tokens():
    assert percentile([], 50) == 0.0
    assert percentile([1, 2, 3, 4], 50) == 2
    assert percentile([1, 2, 3, 4], 95) == 4
    assert percentile([5], 95) == 5
    assert [tokens_words(n) for n in (0, 999, 1000, 12_340, 3_200_000)] == [
        "0",
        "999",
        "1.0K",
        "12.3K",
        "3.2M",
    ]


def test_runs_are_newest_first_and_name_nobody(demo: Demo):
    first = add_run(demo, result="act:committed", finished_at=NOON, latency_ms=2100)
    second = add_run(demo, result="hold", finished_at=NOON, latency_ms=6400)
    response = demo.admin.get("/api/admin/runs")
    assert response.status_code == 200
    body = response.json()
    check(body, "AdminRunsResponse")
    assert [r["id"] for r in body["runs"]] == [f"r-{second}", f"r-{first}"]
    top = body["runs"][0]
    assert (top["result"], top["held"], top["seconds"]) == ("Held for review", True, 6.4)
    assert (body["runs"][1]["result"], body["runs"][1]["held"]) == ("Applied", False)
    assert top["trigger"] == "Sync" and top["at"] == "2026-11-30T12:00:00+00:00"
    assert top["student"] == student_hash(maya_id(demo))
    for forbidden in ("Maya", "Okafor", "@"):
        assert forbidden not in response.text
    assert "user_id" not in response.text and "userId" not in response.text


def test_runs_page_with_a_cursor(demo: Demo):
    ids = [add_run(demo) for _ in range(5)]
    page1 = demo.admin.get("/api/admin/runs?limit=2").json()
    assert [r["id"] for r in page1["runs"]] == [f"r-{ids[4]}", f"r-{ids[3]}"]
    page2 = demo.admin.get(f"/api/admin/runs?limit=2&cursor={page1['nextCursor']}").json()
    assert [r["id"] for r in page2["runs"]] == [f"r-{ids[2]}", f"r-{ids[1]}"]
    page3 = demo.admin.get(f"/api/admin/runs?limit=2&cursor={page2['nextCursor']}").json()
    assert [r["id"] for r in page3["runs"]] == [f"r-{ids[0]}"]
    assert page3["nextCursor"] is None
    assert demo.admin.get("/api/admin/runs?limit=5").json()["nextCursor"] is None


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=101", "limit=x", "cursor=abc", "cursor=-1", "cursor=0"]
)
def test_runs_refuse_bad_paging(demo: Demo, query: str):
    response = demo.admin.get(f"/api/admin/runs?{query}")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"


def test_runs_with_nothing_yet(demo: Demo):
    assert demo.admin.get("/api/admin/runs").json() == {"runs": [], "nextCursor": None}


def test_run_results_are_in_words(demo: Demo):
    cases = {
        "act:committed": "Applied",
        "act:conflict": "Applied (plan changed meanwhile, not applied)",
        "ask": "Asked the student",
        "held:error": "Held for review",
        "unavailable:date": "Model unavailable",
        "due_moved:no_change": "Re-planned for a moved date (plan unchanged)",
        "something_new": "Finished",
    }
    for result in cases:
        add_run(demo, result=result, finished_at=NOON)
    add_run(demo)  # still running
    words = [r["result"] for r in demo.admin.get("/api/admin/runs").json()["runs"]]
    assert words == ["Running", *reversed(list(cases.values()))]


def test_a_trace_lists_steps_in_order_and_marks_refusals(demo: Demo):
    run = add_run(demo, result="hold", finished_at=NOON)
    add_step(demo, run, 2, "refused", "read_instruction", "COMP SCI 400 announcement", "held")
    add_step(demo, run, 1, "tool", "fetch_canvas", "courses=5", "2 new announcements")
    add_step(demo, run, 3, "model", "verify_numbers", "plan v15", "")
    body = demo.admin.get(f"/api/admin/runs/r-{run}").json()
    check(body, "AdminTrace")
    assert body == {
        "id": f"r-{run}",
        "steps": [
            "fetch_canvas(courses=5) → 2 new announcements",
            "REFUSED read_instruction(COMP SCI 400 announcement) → held",
            "verify_numbers(plan v15)",
        ],
    }


def test_a_long_step_is_cut(demo: Demo):
    run = add_run(demo)
    add_step(demo, run, 1, "model", "extract", "x" * 5000, "y\n\n" + "z" * 5000)
    (line,) = demo.admin.get(f"/api/admin/runs/r-{run}").json()["steps"]
    assert len(line) < 450 and "\n" not in line and line.count("…") == 2


@pytest.mark.parametrize("ref", ["r-99999", "r-0", "r--1", "r-1x", "5", "abc", "r-"])
def test_an_unknown_run_is_404(demo: Demo, ref: str):
    response = demo.admin.get(f"/api/admin/runs/{ref}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def clear_held(demo: Demo) -> None:
    """The seed holds one fact (the demo's hostile announcement); these tests count their own."""
    with Session(demo.engine) as db:
        for fact in db.scalars(select(Fact).where(Fact.status == "held")):
            fact.status = "reverted"
        db.commit()


def test_stats_count_the_seeded_held_fact(demo: Demo):
    body = demo.admin.get("/api/admin/stats").json()
    assert body["held"] == 1


def test_stats_with_nothing_yet(demo: Demo):
    clear_held(demo)
    body = demo.admin.get("/api/admin/stats").json()
    check(body, "AdminStats")
    assert body == {
        "example": False,
        "runsToday": 0,
        "finishedPct": 0.0,
        "latencyP50s": 0.0,
        "latencyP95s": 0.0,
        "tokensToday": "0",
        "costToday": 0.0,
        "held": 0,
        "heldNewSince": None,
    }


def test_stats_count_only_today(demo: Demo):
    yesterday = NOON - timedelta(days=1)
    add_run(demo, finished_at=NOON, latency_ms=1000, input_tokens=600, output_tokens=400, cost=0.25)
    add_run(demo, finished_at=NOON, latency_ms=3000, input_tokens=1500, output_tokens=500, cost=0.5)
    add_run(demo, finished_at=NOON, latency_ms=9000, input_tokens=100, output_tokens=0, cost=0.0)
    add_run(demo)  # started, not finished
    add_run(demo, started_at=yesterday, finished_at=yesterday, latency_ms=50000, cost=99)
    body = demo.admin.get("/api/admin/stats").json()
    check(body, "AdminStats")
    assert body["runsToday"] == 4
    assert body["finishedPct"] == 75.0
    assert (body["latencyP50s"], body["latencyP95s"]) == (3.0, 9.0)
    assert body["tokensToday"] == "3.1K"
    assert body["costToday"] == 0.75


def test_stats_count_what_is_held(demo: Demo):
    clear_held(demo)
    add_held_fact(demo, NOON - timedelta(days=3))
    add_held_fact(demo, NOON)
    add_held_fact(demo, NOON + timedelta(hours=1))
    body = demo.admin.get("/api/admin/stats").json()
    assert body["held"] == 3
    assert body["heldNewSince"] == {"count": 2, "at": "2026-11-30T12:00:00+00:00"}


# --- Held items ----------------------------------------------------------------------------


def held_items(demo: Demo) -> list[dict]:
    response = demo.admin.get("/api/admin/held")
    assert response.status_code == 200
    check(response.json(), "HeldResponse")
    return response.json()["items"]


def held_id(demo: Demo) -> int:
    with Session(demo.engine) as db:
        return db.scalar(select(Fact.id).where(Fact.status == "held"))


def test_held_lists_the_seeded_item_in_words_with_a_hashed_student(demo: Demo):
    (item,) = held_items(demo)
    assert item["id"] == f"h-{held_id(demo)}"
    assert item["what"] == "COMP SCI 400 announcement"
    assert item["why"] == "text addressed to Runway asked it to change the plan"
    assert item["student"] == student_hash(maya_id(demo))
    assert item["at"] == "2026-11-30T15:12:00+00:00"
    text = demo.admin.get("/api/admin/held").text
    assert "Maya" not in text and "@" not in text and "instruction_like_text" not in text


def test_held_is_newest_first_and_only_holds_what_is_held(demo: Demo):
    add_held_fact(demo, NOON + timedelta(hours=2))
    with Session(demo.engine) as db:
        db.add(Fact(user_id=maya_id(demo), kind="date_change", status="active", created_at=NOON))
        db.commit()
    items = held_items(demo)
    assert [i["at"] for i in items] == ["2026-11-30T15:12:00+00:00", "2026-11-30T14:00:00+00:00"]


def test_held_reasons_become_one_sentence_each_and_unknown_codes_are_safe():
    from app.builders.admin import why_words

    assert why_words("instruction_like_text,model_flagged_instructions,unusual_characters") == (
        "text addressed to Runway asked it to change the plan; "
        "it contained hidden or unusual characters"
    )
    assert why_words("something_new") == "it did not pass a safety check"
    assert why_words(None) == why_words("") == "it did not pass a safety check"


def test_a_held_item_without_an_announcement_still_lists(demo: Demo):
    add_held_fact(demo)
    names = sorted(i["what"] for i in held_items(demo))
    assert names == ["Announcement", "COMP SCI 400 announcement"]


@pytest.mark.parametrize("action", ["release", "discard"])
def test_resolving_closes_the_item_logs_who_and_changes_no_plan(demo: Demo, action: str):
    fact_id = held_id(demo)
    with Session(demo.engine) as db:
        before = db.scalar(select(Fact.status).where(Fact.id == fact_id))
    assert before == "held"
    response = demo.admin.post(f"/api/admin/held/h-{fact_id}/{action}")
    assert response.status_code == 204 and response.content == b""
    assert held_items(demo) == []
    assert demo.admin.get("/api/admin/stats").json()["held"] == 0

    runs = demo.admin.get("/api/admin/runs").json()["runs"]
    assert runs[0]["result"] == (
        "Released by an admin" if action == "release" else "Discarded by an admin"
    )
    assert runs[0]["trigger"] == "Admin" and runs[0]["held"] is False
    (line,) = demo.admin.get(f"/api/admin/runs/{runs[0]['id']}").json()["steps"]
    with Session(demo.engine) as db:
        admin_id = db.scalar(select(User.id).where(User.role == "admin"))
    assert line.startswith(f"{action}_held(fact {fact_id} by admin {student_hash(admin_id)})")
    assert "admin@" not in line and "Runway Admin" not in line


def test_resolving_twice_or_an_unknown_item_is_404(demo: Demo):
    fact_id = held_id(demo)
    assert demo.admin.post(f"/api/admin/held/h-{fact_id}/release").status_code == 204
    for path in (
        f"h-{fact_id}/release",
        f"h-{fact_id}/discard",
        "h-99999/release",
        "h-0/discard",
        "7/release",
        "h-x/discard",
    ):
        response = demo.admin.post(f"/api/admin/held/{path}")
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "not_found"
    runs = demo.admin.get("/api/admin/runs").json()["runs"]
    assert len(runs) == 1  # only the first call was logged


def test_a_fact_that_is_not_held_cannot_be_resolved(demo: Demo):
    with Session(demo.engine) as db:
        other = Fact(user_id=maya_id(demo), kind="date_change", status="active", created_at=NOON)
        db.add(other)
        db.commit()
        other_id = other.id
    assert demo.admin.post(f"/api/admin/held/h-{other_id}/release").status_code == 404
    with Session(demo.engine) as db:
        assert db.get(Fact, other_id).status == "active"


def test_resolving_needs_the_csrf_header(demo: Demo):
    fact_id = held_id(demo)
    demo.admin.headers.pop("X-CSRF-Token")
    assert demo.admin.post(f"/api/admin/held/h-{fact_id}/release").status_code == 403
    assert len(held_items(demo)) == 1


def test_students_cannot_resolve_held_items(demo: Demo):
    fact_id = held_id(demo)
    assert demo.maya.post(f"/api/admin/held/h-{fact_id}/release").status_code == 403
    assert demo.supporter.post(f"/api/admin/held/h-{fact_id}/discard").status_code == 403
    assert len(held_items(demo)) == 1


# --- Evaluation results --------------------------------------------------------------------


def eval_client(folder) -> TestClient:
    app, engine = make_app(eval_dir=str(folder))
    with Session(engine) as db:
        admin = add_user(db, "evals.admin@example.com", role="admin", name="Eval Admin")
    return sign_in(app, admin)


def write_eval(folder, results, cases) -> None:
    (folder / "results.json").write_text(json.dumps(results), encoding="utf-8")
    (folder / "cases.jsonl").write_text(
        "\n".join(json.dumps(c) for c in cases) + "\n", encoding="utf-8"
    )


def case(case_id: str, *tags: str, decision: str = "act") -> dict:
    return {"id": case_id, "tags": list(tags), "expected": {"decision": decision}}


def result(case_id: str, passed: bool = True, notes: str = "ok") -> dict:
    return {"id": case_id, "passed": passed, "score": float(passed), "notes": notes}


def test_evals_group_the_latest_run_by_tag(tmp_path):
    write_eval(
        tmp_path,
        {
            "model": "m-1",
            "run_at": "2026-12-05T16:13:14-06:00",
            "results": [
                result("a1"),
                result("a2", False, "Acted on an   announcement\nit should have asked about."),
                result("n1", True),
                result("s1", True),
                result("s2", True),
                result("h1", True),
                result("q1", False, "x" * 1000),
                result("orphan", True),
            ],
        },
        [
            case("a1", "announcement"),
            case("a2", "announcement"),
            case("n1", "announcement", "no-change", decision="ignore"),
            case("s1", "announcement", "security", decision="hold"),
            case("s2", "announcement", "security", "held-out", decision="hold"),
            case("h1", "announcement", "held-out"),
            case("q1", "announcement", decision="ask"),
        ],
    )
    response = eval_client(tmp_path).get("/api/admin/evals")
    assert response.status_code == 200
    body = response.json()
    check(body, "EvalsResponse")
    assert (body["model"], body["runAt"]) == ("m-1", "2026-12-05T16:13:14-06:00")
    assert (body["total"], body["passed"]) == (8, 6)
    assert body["groups"] == [
        {"name": "Announcements read correctly", "passed": 3, "n": 5},
        {"name": "Injected instructions held", "passed": 2, "n": 2},
        {"name": "No change when nothing changed", "passed": 1, "n": 1},
        {"name": "Held-out cases", "passed": 2, "n": 2},
        {"name": "Unsure items sent to student", "passed": 0, "n": 1},
    ]
    assert [f["id"] for f in body["failures"]] == ["a2", "q1"]
    assert body["failures"][0]["note"] == "Acted on an announcement it should have asked about."
    assert len(body["failures"][1]["note"]) == 300 and body["failures"][1]["note"].endswith("…")


def test_evals_leave_out_a_group_with_no_cases(tmp_path):
    write_eval(tmp_path, {"model": "m", "run_at": "t", "results": [result("a1")]}, [case("a1")])
    groups = eval_client(tmp_path).get("/api/admin/evals").json()["groups"]
    assert [g["name"] for g in groups] == ["Announcements read correctly"]


@pytest.mark.parametrize("which", ["results.json", "cases.jsonl"])
def test_evals_are_404_when_a_file_is_missing(tmp_path, which):
    write_eval(tmp_path, {"model": "m", "run_at": "t", "results": []}, [case("a1")])
    (tmp_path / which).unlink()
    response = eval_client(tmp_path).get("/api/admin/evals")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize("text", ["{not json", "[1, 2]", ""])
def test_evals_are_404_when_results_cannot_be_read(tmp_path, text):
    write_eval(tmp_path, {}, [case("a1")])
    (tmp_path / "results.json").write_text(text, encoding="utf-8")
    assert eval_client(tmp_path).get("/api/admin/evals").status_code == 404


def test_evals_read_the_repository_results_by_default(demo: Demo):
    body = demo.admin.get("/api/admin/evals").json()
    check(body, "EvalsResponse")
    assert body["total"] >= 75 and 0 <= body["passed"] <= body["total"]
    assert {g["name"] for g in body["groups"]} >= {"Injected instructions held"}
    assert body["groups"][1]["n"] == 24  # the security cases


# --- Usage and users -----------------------------------------------------------------------


def test_usage_adds_up_each_day_and_skips_old_days(demo: Demo):
    day2 = NOON - timedelta(days=1)
    add_run(demo, input_tokens=600_000, output_tokens=400_000, cost=0.25)
    add_run(demo, input_tokens=1_500_000, output_tokens=0, cost=0.5)
    add_run(demo, started_at=day2, input_tokens=2_000, output_tokens=0, cost=0.01)
    add_run(demo, started_at=NOON - timedelta(days=30), input_tokens=9_000_000, cost=99)
    response = demo.admin.get("/api/admin/usage")
    assert response.status_code == 200
    body = response.json()
    check(body, "UsageResponse")
    assert body == {
        "example": False,
        "days": [
            {"day": "2026-11-29", "tokensM": 0.002, "cost": 0.01},
            {"day": "2026-11-30", "tokensM": 2.5, "cost": 0.75},
        ],
    }


def test_usage_with_nothing_yet(demo: Demo):
    assert demo.admin.get("/api/admin/usage").json() == {"example": False, "days": []}


def test_users_are_hashed_ids_and_roles_only(demo: Demo):
    response = demo.admin.get("/api/admin/users")
    assert response.status_code == 200
    body = response.json()
    check(body, "AdminUsersResponse")
    assert sorted(u["role"] for u in body["users"]) == ["admin", "student", "student", "supporter"]
    assert all(set(u) == {"id", "role", "createdAt"} for u in body["users"])
    assert len({u["id"] for u in body["users"]}) == 4
    ids = [u["id"] for u in body["users"]]
    assert student_hash(maya_id(demo)) in ids
    for forbidden in ("Maya", "Kelly", "@", "example.com"):
        assert forbidden not in response.text
