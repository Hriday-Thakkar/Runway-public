"""Sharing, accepting an invite, the supporter's pages and notes (B2).

The seeded demo already has Kelly Brooks (supporter) sharing with Maya (status and schedule).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.tokens import hash_secret, new_secret
from app.models import FeedbackComment, Share, SupporterNote, User, ViewLogEntry
from tests.api.seeded import Demo, make_demo
from tests.helpers import PASSWORD, add_user, assert_not_visible, make_client, sign_in
from tests.ts_contract import check

NEW_ACCOUNT = {"email": "new.advisor@example.com", "password": PASSWORD, "name": "Nia Advisor"}


@pytest.fixture
def demo() -> Demo:
    return make_demo()


def maya_ref(demo: Demo) -> str:
    return demo.supporter.get("/api/supporter/students").json()["students"][0]["id"]


def invite(client, **changes) -> dict:
    body = {"email": None, "relationship": "Tutor", "scopes": ["status"]} | changes
    response = client.post("/api/sharing/invites", json=body)
    assert response.status_code == 201, response.text
    return response.json()["invite"]


def token_of(link: str) -> str:
    return link.rsplit("/", 1)[1]


def keys(value) -> set[str]:
    """Every object key anywhere in a JSON value."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def log_rows(demo: Demo, event: str | None = None) -> int:
    with Session(demo.engine) as db:
        rows = db.scalars(select(ViewLogEntry)).all()
    return len([r for r in rows if event in (None, r.event)])


# --- The student's page --------------------------------------------------------------------


def test_sharing_lists_the_supporter_and_the_log_newest_first(demo: Demo):
    response = demo.maya.get("/api/sharing")
    assert response.status_code == 200
    body = response.json()
    check(body, "SharingResponse")
    [kelly] = body["supporters"]
    assert kelly["name"] == "Kelly Brooks" and kelly["initials"] == "KB"
    assert kelly["relationship"] == "Advisor" and kelly["scopes"] == ["status", "schedule"]
    assert kelly["lastViewedAt"] == "2026-11-29T19:02:00-06:00"
    assert [e["text"] for e in body["viewLog"]] == [
        "Kelly Brooks viewed your summary",
        "Kelly Brooks viewed your summary",
        "Kelly Brooks accepted your invite",
    ]
    assert body["pendingInvites"] == []
    assert body["neverShareable"] == ["Study Buddy chats", "instructor feedback", "emails"]


def test_another_student_sees_nothing_of_it(demo: Demo):
    body = demo.other.get("/api/sharing").json()
    assert body["supporters"] == [] and body["viewLog"] == [] and body["pendingInvites"] == []


def test_an_invite_is_pending_until_accepted(demo: Demo):
    made = invite(demo.maya, email="Mom@Example.com", relationship="Parent")
    assert made["email"] == "mom@example.com" and made["scopes"] == ["status"]
    assert made["link"] == f"https://testserver/join/{made['code']}"
    body = demo.maya.get("/api/sharing").json()
    check(body, "SharingResponse")
    assert [p["id"] for p in body["pendingInvites"]] == [made["id"]]
    assert len(body["supporters"]) == 1  # still only Kelly


def test_a_link_only_invite_has_no_email_and_grades_are_opt_in(demo: Demo):
    made = invite(demo.maya, scopes=["grades", "status"])
    check({"invite": made}, "InviteResponse")
    assert made["email"] is None and made["scopes"] == ["status", "grades"]
    assert invite(demo.maya)["scopes"] == ["status"]


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"email": "not-an-email"}, "email"),
        ({"relationship": "Cousin"}, "relationship"),
        ({"scopes": []}, "scopes"),
        ({"scopes": ["schedule"]}, "scopes"),  # status is the base
        ({"scopes": ["status", "chats"]}, "scopes"),
    ],
)
def test_a_bad_invite_is_refused(demo: Demo, changes, field):
    body = {"email": None, "relationship": "Tutor", "scopes": ["status"]} | changes
    response = demo.maya.post("/api/sharing/invites", json=body)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"
    assert response.json()["error"]["fields"] == [field]
    assert demo.maya.get("/api/sharing").json()["pendingInvites"] == []


def test_the_link_uses_the_public_url_setting(demo: Demo):
    object.__setattr__(demo.app.state.settings, "public_url", "https://runway.example")
    assert invite(demo.maya)["link"].startswith("https://runway.example/join/")


def test_scopes_can_be_changed(demo: Demo):
    sid = demo.maya.get("/api/sharing").json()["supporters"][0]["id"]
    response = demo.maya.patch(
        f"/api/sharing/supporters/{sid}", json={"scopes": ["status", "grades"]}
    )
    assert response.status_code == 200
    assert response.json()["supporters"][0]["scopes"] == ["status", "grades"]
    bad = demo.maya.patch(f"/api/sharing/supporters/{sid}", json={"scopes": ["schedule"]})
    assert bad.status_code == 400
    assert demo.maya.get("/api/sharing").json()["supporters"][0]["scopes"] == ["status", "grades"]


def test_stopping_sharing_logs_it_and_closes_the_door(demo: Demo):
    sid = demo.maya.get("/api/sharing").json()["supporters"][0]["id"]
    ref = maya_ref(demo)
    response = demo.maya.delete(f"/api/sharing/supporters/{sid}")
    assert response.status_code == 200
    body = response.json()
    check(body, "SharingResponse")
    assert body["supporters"] == []
    assert body["viewLog"][0]["text"] == "You stopped sharing with Kelly Brooks"
    # The supporter is locked out at once, and the roster is empty.
    assert demo.supporter.get(f"/api/supporter/students/{ref}/summary").status_code == 404
    assert demo.supporter.get("/api/supporter/students").json()["students"] == []
    # Repeating it changes nothing.
    again = demo.maya.delete(f"/api/sharing/supporters/{sid}")
    assert again.status_code == 200 and again.json() == body


def test_a_pending_invite_can_be_cancelled_and_its_link_dies(demo: Demo):
    made = invite(demo.maya)
    assert demo.maya.delete(f"/api/sharing/supporters/sp_{made['id'][4:]}").status_code == 404
    assert demo.maya.delete(f"/api/sharing/supporters/{made['id']}").status_code == 200
    assert demo.maya.get("/api/sharing").json()["pendingInvites"] == []
    accept = demo.anonymous.post(f"/api/invites/{token_of(made['link'])}/accept", json=NEW_ACCOUNT)
    assert accept.status_code == 404


def test_other_peoples_shares_are_not_visible(demo: Demo):
    sid = demo.maya.get("/api/sharing").json()["supporters"][0]["id"]
    assert_not_visible(demo.other, f"/api/sharing/supporters/{sid}", method="DELETE")
    assert_not_visible(
        demo.other, f"/api/sharing/supporters/{sid}", method="PATCH", json={"scopes": ["status"]}
    )
    assert demo.maya.get("/api/sharing").json()["supporters"][0]["id"] == sid  # untouched
    # "inv_1" is the same row but names the wrong kind of thing: it is an active supporter.
    for bad in ("sp_x", "sp_-1", "sp_999", "inv_1", "x"):
        assert demo.maya.delete(f"/api/sharing/supporters/{bad}").status_code == 404


def test_only_students_manage_sharing_and_writes_need_csrf(demo: Demo):
    for client in (demo.supporter, demo.admin):
        assert client.get("/api/sharing").status_code == 403
        assert client.post("/api/sharing/invites", json={}).status_code == 403
    assert demo.anonymous.get("/api/sharing").status_code == 401
    del demo.maya.headers["X-CSRF-Token"]
    body = {"email": None, "relationship": "Tutor", "scopes": ["status"]}
    assert demo.maya.post("/api/sharing/invites", json=body).status_code == 403
    assert demo.maya.delete("/api/sharing/supporters/sp_1").status_code == 403


# --- Accepting -----------------------------------------------------------------------------


def test_someone_new_accepts_creates_an_account_and_is_signed_in(demo: Demo):
    made = invite(demo.maya, email=NEW_ACCOUNT["email"], relationship="Parent")
    client = make_client(demo.app)  # no CSRF header: the token is the credential
    response = client.post(f"/api/invites/{token_of(made['link'])}/accept", json=NEW_ACCOUNT)
    assert response.status_code == 200, response.text
    assert response.json()["user"]["role"] == "supporter"
    assert response.json()["student"] == {"name": "Maya Okafor"}
    assert client.get("/api/auth/me").json()["user"]["name"] == "Nia Advisor"
    roster = client.get("/api/supporter/students").json()
    assert [s["name"] for s in roster["students"]] == ["Maya Okafor"]
    body = demo.maya.get("/api/sharing").json()
    assert body["pendingInvites"] == [] and len(body["supporters"]) == 2
    assert body["viewLog"][0]["text"] == "Nia Advisor accepted your invite"
    assert log_rows(demo, "accepted") == 2


def test_an_invite_works_once(demo: Demo):
    made = invite(demo.maya)
    url = f"/api/invites/{token_of(made['link'])}/accept"
    assert make_client(demo.app).post(url, json=NEW_ACCOUNT).status_code == 200
    second = make_client(demo.app).post(url, json=NEW_ACCOUNT | {"email": "b@example.com"})
    assert second.status_code == 404
    with Session(demo.engine) as db:
        assert db.scalars(select(User).where(User.email == "b@example.com")).first() is None


def test_a_signed_in_supporter_links_their_account(demo: Demo):
    made = invite(demo.other, relationship="Advisor")  # Sam Other invites Kelly
    response = demo.supporter.post(f"/api/invites/{token_of(made['link'])}/accept")
    assert response.status_code == 200
    names = [s["name"] for s in demo.supporter.get("/api/supporter/students").json()["students"]]
    assert sorted(names) == ["Maya Okafor", "Sam Other"]


def test_an_invite_for_an_address_is_for_that_address_only(demo: Demo):
    made = invite(demo.maya, email="someone@example.com")
    url = f"/api/invites/{token_of(made['link'])}/accept"
    assert make_client(demo.app).post(url, json=NEW_ACCOUNT).status_code == 404
    assert demo.supporter.post(url).status_code == 404  # Kelly's address is another one
    right = NEW_ACCOUNT | {"email": "Someone@Example.com"}
    assert make_client(demo.app).post(url, json=right).status_code == 200


def test_accepting_needs_an_account_when_not_signed_in(demo: Demo):
    url = f"/api/invites/{token_of(invite(demo.maya)['link'])}/accept"
    anonymous = make_client(demo.app)
    assert anonymous.post(url).status_code == 400
    weak = anonymous.post(url, json=NEW_ACCOUNT | {"password": "short"})
    assert weak.status_code == 400 and weak.json()["error"]["fields"] == ["password"]
    taken = anonymous.post(url, json=NEW_ACCOUNT | {"email": "maya@example.com"})
    assert taken.status_code == 400 and taken.json()["error"]["fields"] == ["email"]
    assert anonymous.post(url, json=NEW_ACCOUNT | {"email": "no-at"}).status_code == 400
    # None of those used the invite up.
    assert anonymous.post(url, json=NEW_ACCOUNT).status_code == 200


def test_a_student_cannot_accept_and_an_unknown_token_is_404(demo: Demo):
    url = f"/api/invites/{token_of(invite(demo.maya)['link'])}/accept"
    assert demo.other.post(url).status_code == 403
    assert demo.anonymous.post("/api/invites/nope/accept", json=NEW_ACCOUNT).status_code == 404


def test_accepting_twice_for_one_student_is_refused(demo: Demo):
    made = invite(demo.maya)  # Kelly already sees Maya
    response = demo.supporter.post(f"/api/invites/{token_of(made['link'])}/accept")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "already_sharing"


def test_only_the_hash_of_the_token_is_stored(demo: Demo):
    made = invite(demo.maya)
    with Session(demo.engine) as db:
        stored = db.scalars(select(Share.invite_token_hash)).all()
    code = made["code"]
    assert code not in stored and code.replace("-", "") not in stored and len(stored[-1]) == 64


# --- Invite codes ---------------------------------------------------------------------------------


def test_a_code_is_ten_unambiguous_characters_with_a_dash(demo: Demo):
    codes = {invite(demo.maya)["code"] for _ in range(5)}
    assert len(codes) == 5
    for code in codes:
        assert re.fullmatch(r"[A-HJKMNP-Z2-9]{5}-[A-HJKMNP-Z2-9]{5}", code), code


@pytest.mark.parametrize(
    "typed", [str.lower, lambda c: c.replace("-", ""), lambda c: f"  {c[:3]} {c[3:]} "]
)
def test_a_code_is_read_without_case_spaces_or_the_dash(demo: Demo, typed):
    code = invite(demo.maya)["code"]
    response = make_client(demo.app).post(f"/api/invites/{typed(code)}/accept", json=NEW_ACCOUNT)
    assert response.status_code == 200, response.text


def test_a_code_stops_working_after_seven_days(demo: Demo):
    made = invite(demo.maya)
    with Session(demo.engine) as db:
        share = db.scalars(select(Share).where(Share.status == "pending")).one()
        share.created_at = share.created_at - timedelta(days=7, minutes=1)
        db.commit()
    url = f"/api/invites/{made['code']}/accept"
    assert make_client(demo.app).post(url, json=NEW_ACCOUNT).status_code == 404


def test_the_student_sees_when_a_code_expires(demo: Demo):
    made = invite(demo.maya)
    pending = demo.maya.get("/api/sharing").json()["pendingInvites"][0]
    sent, until = (datetime.fromisoformat(pending[k]) for k in ("sentAt", "expiresAt"))
    assert until - sent == timedelta(days=7) and made["expiresAt"] == pending["expiresAt"]


def test_a_link_made_before_codes_still_works(demo: Demo):
    old = new_secret()
    with Session(demo.engine) as db:
        maya = db.scalars(select(User).where(User.email == "maya@example.com")).one()
        db.add(
            Share(
                student_id=maya.id,
                relationship="Tutor",
                scopes=["status"],
                status="pending",
                invite_token_hash=hash_secret(old),
            )
        )
        db.commit()
    response = make_client(demo.app).post(f"/api/invites/{old}/accept", json=NEW_ACCOUNT)
    assert response.status_code == 200, response.text


# --- The supporter's pages -----------------------------------------------------------------


def test_the_roster_has_only_what_is_shared(demo: Demo):
    response = demo.supporter.get("/api/supporter/students")
    assert response.status_code == 200
    body = response.json()
    # ts_contract cannot read `RosterStudent` (a Partial<Record>), so the shape is checked by hand.
    assert set(body) == {"supporter", "students"}
    assert body["supporter"] == {
        "name": "Kelly Brooks",
        "initials": "KB",
        "role": "Academic advisor",
    }
    [maya] = body["students"]
    assert maya["name"] == "Maya Okafor" and maya["meta"] == "Junior · Statistics"
    assert maya["shares"] == ["status", "schedule"]
    assert maya["weeks"][0]["start"] == "2026-11-30" and len(maya["weeks"]) == 3
    assert sum(maya["labelCounts"].values()) == 5
    assert "grade" not in json.dumps(body)


def test_the_roster_is_empty_for_a_supporter_nobody_shared_with(demo: Demo):
    with Session(demo.engine) as db:
        stranger = add_user(db, "stranger@example.com", role="supporter", name="Sam Stranger")
    client = sign_in(demo.app, stranger)
    assert client.get("/api/supporter/students").json()["students"] == []
    assert client.get(f"/api/supporter/students/{maya_ref(demo)}/summary").status_code == 404
    assert (
        client.post(
            f"/api/supporter/students/{maya_ref(demo)}/notes", json={"text": "hi"}
        ).status_code
        == 404
    )


def test_every_summary_read_adds_a_view_log_row(demo: Demo):
    ref = maya_ref(demo)
    before = log_rows(demo, "viewed")
    for n in (1, 2):
        assert demo.supporter.get(f"/api/supporter/students/{ref}/summary").status_code == 200
        assert log_rows(demo, "viewed") == before + n
    log = demo.maya.get("/api/sharing").json()
    assert log["viewLog"][0]["text"] == "Kelly Brooks viewed your summary"
    assert len(log["viewLog"]) == 5
    # A refused read writes nothing.
    demo.supporter.get("/api/supporter/students/st_9999/summary")
    assert log_rows(demo, "viewed") == before + 2
    demo.supporter.get("/api/supporter/students")
    assert log_rows(demo, "viewed") == before + 2


def test_no_grade_exists_when_grades_are_not_shared(demo: Demo):
    response = demo.supporter.get(f"/api/supporter/students/{maya_ref(demo)}/summary")
    body = response.json()
    check(body, "SupporterSummary")
    assert body["shares"] == ["status", "schedule"]
    assert "grade" not in keys(body)
    assert "84.6" not in json.dumps(body)
    assert [c["code"] for c in body["classes"]][:2] == ["STAT 301", "ENGL 201"]
    assert body["classes"][0]["label"] == "Strong"  # STAT, 0.859 with the spec formula


def test_grades_appear_only_after_the_student_shares_them(demo: Demo):
    sid = demo.maya.get("/api/sharing").json()["supporters"][0]["id"]
    ref = maya_ref(demo)
    demo.maya.patch(f"/api/sharing/supporters/{sid}", json={"scopes": ["status", "grades"]})
    body = demo.supporter.get(f"/api/supporter/students/{ref}/summary").json()
    check(body, "SupporterSummary")
    assert body["shares"] == ["status", "grades"]
    grades = {c["key"]: c["grade"] for c in body["classes"]}
    assert grades["STAT"] == 84.6 and grades["MATH"] is not None
    # And switching them off again removes the field again.
    demo.maya.patch(f"/api/sharing/supporters/{sid}", json={"scopes": ["status"]})
    after = demo.supporter.get(f"/api/supporter/students/{ref}/summary").json()
    assert "grade" not in keys(after)


def test_the_schedule_scope_adds_dates_to_the_brief(demo: Demo):
    sid = demo.maya.get("/api/sharing").json()["supporters"][0]["id"]
    ref = maya_ref(demo)
    with_dates = demo.supporter.get(f"/api/supporter/students/{ref}/summary").json()["brief"]
    demo.maya.patch(f"/api/sharing/supporters/{sid}", json={"scopes": ["status"]})
    plain = demo.supporter.get(f"/api/supporter/students/{ref}/summary").json()["brief"]
    assert with_dates["paragraph"].count("{") == 3 == len(with_dates["dataChips"])
    assert any("Dec" in chip for chip in with_dates["dataChips"])
    assert plain["dataChips"][1].endswith("next week")
    assert not any(any(m in chip for m in ("Dec", "Nov")) for chip in plain["dataChips"])
    assert "Dec" not in plain["headline"] + "".join(plain["suggestions"])
    assert "No need to ask about grades" in plain["suggestions"][-1]


def test_the_brief_says_the_busiest_week(demo: Demo):
    brief = demo.supporter.get(f"/api/supporter/students/{maya_ref(demo)}/summary").json()["brief"]
    assert brief["headline"] == "The week of Dec 14 is Maya's busiest stretch"
    assert brief["dataChips"][0].startswith("Normal")
    assert brief["dataChips"][2].startswith("Crunch · 4 finals")
    assert brief["footnote"].startswith("Written by Runway from what Maya shares.")


def test_the_summary_leaves_out_what_is_never_shared(demo: Demo):
    with Session(demo.engine) as db:
        comments = [c.text for c in db.scalars(select(FeedbackComment)) if c.text]
    assert comments
    sid = demo.maya.get("/api/sharing").json()["supporters"][0]["id"]
    demo.maya.patch(
        f"/api/sharing/supporters/{sid}", json={"scopes": ["status", "schedule", "grades"]}
    )
    text = json.dumps(
        demo.supporter.get(f"/api/supporter/students/{maya_ref(demo)}/summary").json()
    )
    roster = json.dumps(demo.supporter.get("/api/supporter/students").json())
    for comment in comments:
        assert comment not in text and comment not in roster
    for word in ("feedback", "buddy", "email", "chat"):
        assert word not in keys(json.loads(text)) | keys(json.loads(roster))


def test_another_students_summary_is_not_visible(demo: Demo):
    with Session(demo.engine) as db:
        sam = db.scalar(select(User).where(User.email == "other@example.com"))
    url = f"/api/supporter/students/st_{sam.id}/summary"  # Sam never shared with Kelly
    assert_not_visible(demo.supporter, url, method="GET")
    assert_not_visible(
        demo.supporter,
        f"/api/supporter/students/st_{sam.id}/notes",
        method="POST",
        json={"text": "hi"},
    )
    for bad in ("st_x", "st_-1", "maya", "sp_1", "st_%20"):
        assert demo.supporter.get(f"/api/supporter/students/{bad}/summary").status_code == 404


def test_only_supporters_use_the_supporter_pages(demo: Demo):
    ref = maya_ref(demo)
    for client in (demo.maya, demo.other, demo.admin):
        assert client.get("/api/supporter/students").status_code == 403
        assert client.get(f"/api/supporter/students/{ref}/summary").status_code == 403
        assert (
            client.post(f"/api/supporter/students/{ref}/notes", json={"text": "x"}).status_code
            == 403
        )
    assert demo.anonymous.get("/api/supporter/students").status_code == 401


# --- Notes ---------------------------------------------------------------------------------


def test_a_note_reaches_the_students_updates(demo: Demo):
    ref = maya_ref(demo)
    before = demo.maya.get("/api/notifications?tab=updates").json()
    response = demo.supporter.post(
        f"/api/supporter/students/{ref}/notes", json={"text": "  Good luck on Friday!  "}
    )
    assert response.status_code == 201 and response.json() == {"ok": True}
    after = demo.maya.get("/api/notifications?tab=updates").json()
    check(after, "NotificationsResponse")
    assert after["counts"]["updates"] == before["counts"]["updates"] + 1
    card = next(c for c in after["items"] if c["title"] == "Kelly Brooks left you a note")
    assert card["explanation"]["text"] == "Good luck on Friday!" and card["kind"] == "update"
    assert after["counts"]["needsYou"] == before["counts"]["needsYou"]  # the bell is unchanged
    with Session(demo.engine) as db:
        assert [n.text for n in db.scalars(select(SupporterNote))] == ["Good luck on Friday!"]
    assert demo.other.get("/api/notifications?tab=updates").json()["items"] == []


@pytest.mark.parametrize("text", ["", "   ", "x" * 501])
def test_a_bad_note_is_refused(demo: Demo, text):
    response = demo.supporter.post(
        f"/api/supporter/students/{maya_ref(demo)}/notes", json={"text": text}
    )
    assert response.status_code == 400
    assert response.json()["error"]["fields"] == ["text"]
    assert (
        demo.supporter.post(f"/api/supporter/students/{maya_ref(demo)}/notes", json={}).status_code
        == 400
    )


def test_a_note_of_500_characters_is_fine_and_stopped_sharing_stops_notes(demo: Demo):
    ref = maya_ref(demo)
    assert (
        demo.supporter.post(
            f"/api/supporter/students/{ref}/notes", json={"text": "x" * 500}
        ).status_code
        == 201
    )
    sid = demo.maya.get("/api/sharing").json()["supporters"][0]["id"]
    demo.maya.delete(f"/api/sharing/supporters/{sid}")
    assert (
        demo.supporter.post(f"/api/supporter/students/{ref}/notes", json={"text": "hi"}).status_code
        == 404
    )


def test_notes_need_the_csrf_header_and_are_rate_limited(demo: Demo):
    ref = maya_ref(demo)
    url = f"/api/supporter/students/{ref}/notes"
    token = demo.supporter.headers.pop("X-CSRF-Token")
    assert demo.supporter.post(url, json={"text": "hi"}).status_code == 403
    demo.supporter.headers["X-CSRF-Token"] = token
    statuses = [demo.supporter.post(url, json={"text": "hi"}).status_code for _ in range(31)]
    assert statuses[:30] == [201] * 30 and statuses[30] == 429
