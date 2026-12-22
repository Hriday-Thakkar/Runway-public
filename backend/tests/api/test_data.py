"""Export and delete your data (B5, contract 3.7), on the seeded demo."""

from __future__ import annotations

import json
import re

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.builders.data import NOT_EXPORTED, SECRET_COLUMNS, exported_tables
from app.db import Base
from app.models import Share, SupporterNote, User, ViewLogEntry
from tests.api.seeded import Demo, make_demo
from tests.helpers import PASSWORD, make_client


@pytest.fixture
def demo() -> Demo:
    return make_demo()


def rows(demo: Demo, model) -> int:
    with Session(demo.engine) as db:
        return db.scalar(select(func.count()).select_from(model))


def owned_counts(demo: Demo, user_id: int) -> dict[str, int]:
    """Rows that name this student, per table (shares by student, their log and notes by share)."""
    out = {}
    with Session(demo.engine) as db:
        for table in Base.metadata.sorted_tables:
            if table.name == "users":
                cond = table.c.id == user_id
            elif table.name == "shares":
                cond = table.c.student_id == user_id
            elif "user_id" in table.c:
                cond = table.c.user_id == user_id
            else:
                ids = select(Share.id).where(Share.student_id == user_id)
                cond = table.c.share_id.in_(ids)
            out[table.name] = db.scalar(select(func.count()).select_from(table).where(cond))
    return out


# --- Export --------------------------------------------------------------------------------


def test_export_is_a_json_download_with_the_students_rows(demo: Demo):
    response = demo.maya.get("/api/data/export")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    tables = response.json()["tables"]
    assert len(tables["users"]) == 1 and "password_hash" not in tables["users"][0]
    assert tables["courses"] and tables["assessments"] and tables["plan_blocks"]
    assert tables["shares"] and tables["view_log"]


def test_export_counts_match_the_database(demo: Demo):
    with Session(demo.engine) as db:
        uid = db.scalar(select(User.id).where(User.role == "student", User.name != "Sam Other"))
    counts = owned_counts(demo, uid)
    tables = demo.maya.get("/api/data/export").json()["tables"]
    for name, n in counts.items():
        if name not in NOT_EXPORTED:
            assert len(tables[name]) == n, name


# Written out here, not imported: the test must not change when the code's list does.
CREDENTIALS = {"password_hash", "token_hash", "csrf_token", "code_hash", "invite_token_hash"}

# Columns whose names look secret but are not credentials. Adding a name here is a review decision.
HARMLESS = {
    "content_hash",
    "payload_hash",
    "previous_hash",  # hashes of public text
    "syllabus_hash",  # a digest of the syllabus text, kept only to skip re-reading it
    "input_tokens",
    "output_tokens",  # model usage counts
    "color_key",
    "canvas_key",
    "block_key",
    "key",
    "code",
    "canvas_course_id",  # plain identifiers
}

# Every table the export holds today. A new table fails this test until someone reads its columns.
EXPORTED = {
    "users", "sessions", "devices", "syncs", "courses", "assignment_groups", "assessments",
    "announcements", "course_files", "course_documents", "course_staff", "external_links",
    "date_conflicts", "submissions", "feedback_comments", "changes", "facts",
    "confidence_snapshots", "plan_versions", "plan_blocks", "decision_cards", "agent_runs",
    "agent_steps", "shares", "view_log", "supporter_notes",
}  # fmt: skip


def test_export_has_no_credentials(demo: Demo):
    assert CREDENTIALS <= SECRET_COLUMNS
    text = demo.maya.get("/api/data/export").text
    assert not any(f'"{c}"' in text for c in CREDENTIALS)
    assert "$argon2" not in text and "pbkdf2" not in text


def test_every_exported_table_is_known_and_no_secret_looking_column_slips_in():
    assert {t.name for t in exported_tables()} == EXPORTED
    assert NOT_EXPORTED == {"pair_codes"}
    looks_secret = re.compile(r"hash|token|secret|key|password|code", re.I)
    leaking = [
        f"{t.name}.{c.name}"
        for t in exported_tables()
        for c in t.columns
        if looks_secret.search(c.name) and c.name not in SECRET_COLUMNS and c.name not in HARMLESS
    ]
    assert leaking == []


def test_export_holds_no_other_students_rows(demo: Demo):
    with Session(demo.engine) as db:
        other = db.scalar(select(User.id).where(User.name == "Sam Other"))
    text = demo.other.get("/api/data/export").text
    tables = json.loads(text)["tables"]
    assert [u["id"] for u in tables["users"]] == [other]
    # Sam has no data, only their own sign-in; nothing of Maya's.
    assert all(not rows_ for name, rows_ in tables.items() if name not in {"users", "sessions"})
    assert "Maya" not in text


def test_export_needs_a_student(demo: Demo):
    assert demo.anonymous.get("/api/data/export").status_code == 401
    assert demo.supporter.get("/api/data/export").status_code == 403
    assert demo.admin.get("/api/data/export").status_code == 403


# --- Delete --------------------------------------------------------------------------------


def maya_id(demo: Demo) -> int:
    with Session(demo.engine) as db:
        return db.scalar(select(User.id).where(User.role == "student", User.name != "Sam Other"))


def test_delete_removes_every_row_for_the_student_and_no_one_elses(demo: Demo):
    uid = maya_id(demo)
    before = owned_counts(demo, uid)
    assert before["courses"] and before["shares"] and before["view_log"]

    response = demo.maya.post("/api/data/delete", json={"confirm": "DELETE"})

    assert response.status_code == 200 and response.json() == {"ok": True}
    assert {k: v for k, v in owned_counts(demo, uid).items() if v} == {}
    # The supporter and the other student are untouched.
    with Session(demo.engine) as db:
        assert db.scalar(select(func.count()).where(User.role == "supporter")) == 1
        assert db.scalar(select(func.count()).where(User.name == "Sam Other")) == 1
    assert demo.other.get("/api/data/export").status_code == 200


def test_delete_clears_the_cookie_and_is_not_cached(demo: Demo):
    response = demo.maya.post("/api/data/delete", json={"confirm": "DELETE"})
    assert response.headers["cache-control"] == "no-store"
    cookie = response.headers["set-cookie"]
    assert "runway_session=" in cookie and "Max-Age=0" in cookie


def test_delete_ends_the_session(demo: Demo):
    demo.maya.post("/api/data/delete", json={"confirm": "DELETE"})
    assert demo.maya.get("/api/auth/me").status_code == 401
    assert demo.maya.get("/api/data/export").status_code == 401


def test_delete_takes_their_shares_and_notes_but_not_the_supporter_account(demo: Demo):
    assert rows(demo, Share) and rows(demo, ViewLogEntry)
    demo.maya.post("/api/data/delete", json={"confirm": "DELETE"})
    assert rows(demo, Share) == 0 and rows(demo, ViewLogEntry) == 0
    assert rows(demo, SupporterNote) == 0
    assert demo.supporter.get("/api/supporter/students").json()["students"] == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"confirm": "delete"},
        {"confirm": "DELETE "},
        {"confirm": ""},
        {"confirm": True},
        {"confirm": None},
        {"confirmation": "DELETE"},
        {"confirm": "DELETE", "x": 1},
    ],
)
def test_delete_needs_exactly_the_word_delete(demo: Demo, body):
    uid = maya_id(demo)
    before = owned_counts(demo, uid)
    response = demo.maya.post("/api/data/delete", json=body)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"
    assert owned_counts(demo, uid) == before
    assert demo.maya.get("/api/auth/me").status_code == 200


def test_delete_without_a_body_or_csrf_changes_nothing(demo: Demo):
    uid = maya_id(demo)
    before = owned_counts(demo, uid)
    assert demo.maya.post("/api/data/delete").status_code == 400
    raw = make_client(demo.app)
    raw.cookies.update(demo.maya.cookies)
    assert raw.post("/api/data/delete", json={"confirm": "DELETE"}).status_code in (400, 403)
    assert owned_counts(demo, uid) == before


def test_only_a_student_can_delete_and_only_themselves(demo: Demo):
    uid = maya_id(demo)
    before = owned_counts(demo, uid)
    body = {"confirm": "DELETE"}
    assert demo.anonymous.post("/api/data/delete", json=body).status_code == 401
    assert demo.supporter.post("/api/data/delete", json=body).status_code == 403
    assert demo.admin.post("/api/data/delete", json=body).status_code == 403
    # Sam deletes themself; Maya's rows stay.
    assert demo.other.post("/api/data/delete", json=body).status_code == 200
    assert owned_counts(demo, uid) == before


def test_a_deleted_student_can_register_again_with_the_same_email(demo: Demo):
    demo.other.post("/api/data/delete", json={"confirm": "DELETE"})
    response = make_client(demo.app).post(
        "/api/auth/register",
        json={"email": "other@example.com", "password": PASSWORD, "name": "Sam Again"},
    )
    assert response.status_code == 201
