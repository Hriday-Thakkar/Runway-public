"""Roles, device tokens, the app-wide CSRF check and the cross-user helper (P3).

No student routes exist yet, so these tests add small routes to the real app.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth import current_user, require_device, require_role
from app.auth.tokens import hash_secret, new_device_token
from app.db import get_db
from app.errors import ApiError
from app.models import Course, Device, User, repo
from tests.helpers import add_user, assert_not_visible, make_app, make_client, sign_in

probe = APIRouter(prefix="/api/probe")
writes: list[str] = []


@probe.get("/students-only")
def students_only(user: User = Depends(require_role("student"))):
    return {"id": user.id}


@probe.get("/staff")
def staff(user: User = Depends(require_role("supporter", "admin"))):
    return {"id": user.id}


@probe.api_route("/write", methods=["POST", "PUT", "PATCH", "DELETE"])
def write(user: User = Depends(current_user)):
    writes.append(user.email)
    return {}


@probe.get("/courses/{course_id}")
def scoped(course_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    course = repo.get_owned(user.id, db, Course, course_id)
    if course is None:
        raise ApiError(404, "not_found", "We couldn't find that.")
    return {"name": course.name}


@probe.get("/leaky/{course_id}")
def leaky(course_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"name": db.get(Course, course_id).name}


@probe.get("/device")
def device_only(device: Device = Depends(require_device)):
    return {"userId": device.user_id}


@pytest.fixture
def stack():
    app, engine = make_app()
    app.include_router(probe)
    writes.clear()
    yield app, engine
    engine.dispose()


@pytest.fixture
def app(stack):
    return stack[0]


@pytest.fixture
def db(stack):
    with Session(stack[1]) as session:
        yield session


@pytest.fixture
def people(db):
    return {
        role: add_user(db, f"{role}@example.com", role=role)
        for role in ("student", "supporter", "admin")
    }


def code_of(response) -> str:
    return response.json()["error"]["code"]


# --- roles ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("role", "students_status", "staff_status"),
    [("student", 200, 403), ("supporter", 403, 200), ("admin", 403, 200)],
)
def test_require_role(app, people, role, students_status, staff_status):
    client = sign_in(app, people[role])
    first = client.get("/api/probe/students-only")
    second = client.get("/api/probe/staff")
    assert (first.status_code, second.status_code) == (students_status, staff_status)
    refused = first if first.status_code == 403 else second
    assert code_of(refused) == "wrong_role"


def test_require_role_needs_a_session(app):
    assert make_client(app).get("/api/probe/staff").status_code == 401


def test_a_misspelt_role_fails_at_startup():
    with pytest.raises(ValueError):
        require_role("studnet")
    with pytest.raises(ValueError):
        require_role()


# --- CSRF -------------------------------------------------------------------


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_every_unsafe_method_needs_the_csrf_header(app, db, people, method):
    client = sign_in(app, people["student"])
    other = sign_in(app, people["admin"])
    token = client.headers.pop("X-CSRF-Token")
    for sent in ({}, {"X-CSRF-Token": "wrong"}, {"X-CSRF-Token": other.headers["X-CSRF-Token"]}):
        response = client.request(method, "/api/probe/write", headers=sent)
        assert (response.status_code, code_of(response)) == (403, "csrf_failed")
    assert writes == []
    ok = client.request(method, "/api/probe/write", headers={"X-CSRF-Token": token})
    assert ok.status_code == 200
    assert writes == ["student@example.com"]


def test_an_unsafe_request_without_a_session_is_401(app):
    response = make_client(app).post("/api/probe/write", headers={"X-CSRF-Token": "x"})
    assert (response.status_code, code_of(response)) == (401, "not_signed_in")
    assert writes == []


@pytest.mark.parametrize(
    "path", ["/api/ingest/sync/extra", "/api/auth/login/x", "/api/invites/a/b/accept"]
)
def test_csrf_exemptions_match_whole_paths_only(app, path):
    guarded = APIRouter()
    guarded.add_api_route(path, lambda: {}, methods=["POST"])
    app.include_router(guarded)
    assert make_client(app).post(path).status_code == 401


# `/api/ingest/sync`, `/api/extension/pair` and `/api/invites/{token}/accept` are real routes now;
# their exemptions are tested in tests/ingest/test_ingest_router.py,
# tests/api/test_extension_pairing.py and tests/api/test_sharing.py.


@pytest.mark.parametrize("char", ["%0A", "%0D", "%09"])
def test_a_control_character_cannot_borrow_an_exemption(app, char):
    """The URL parser drops these, which would turn `pai<LF>r` into the exempt `pair`."""
    guarded = APIRouter()
    guarded.add_api_route("/api/extension/{name}", lambda name: {}, methods=["DELETE"])
    app.include_router(guarded)
    assert make_client(app).delete(f"/api/extension/pai{char}r").status_code == 401


def test_csrf_still_applies_under_a_root_path(app, people):
    client = sign_in(app, people["student"])
    proxied = TestClient(
        app, base_url="https://testserver", root_path="/runway", cookies=client.cookies
    )
    assert proxied.post("/runway/api/probe/write").status_code == 403
    assert writes == []
    headers = {"X-CSRF-Token": client.headers["X-CSRF-Token"]}
    assert proxied.post("/runway/api/probe/write", headers=headers).status_code == 200
    # Still exempt: the device-token check answers (401), not the CSRF guard (403).
    response = proxied.post("/runway/api/ingest/sync")
    assert (response.status_code, response.json()["error"]["code"]) == (401, "not_signed_in")


# --- cross-user -------------------------------------------------------------


@pytest.fixture
def two_students(app, db):
    a = add_user(db, "a@example.com")
    b = add_user(db, "b@example.com")
    course = Course(
        user_id=a.id,
        canvas_course_id=4411,
        key="STAT",
        code="STAT 301",
        name="Statistics",
        color_key="class-stat",
    )
    db.add(course)
    db.commit()
    return sign_in(app, a), sign_in(app, b), course.id


def test_another_students_row_is_not_visible(app, db, two_students):
    owner, other, course_id = two_students
    assert_not_visible(other, f"/api/probe/courses/{course_id}", owner=owner)
    supporter = add_user(db, "s@example.com", role="supporter")
    assert_not_visible(sign_in(app, supporter), f"/api/probe/courses/{course_id}", owner=owner)


def test_the_helper_catches_a_leak(two_students):
    owner, other, course_id = two_students
    with pytest.raises(AssertionError, match="returned 200"):
        assert_not_visible(other, f"/api/probe/leaky/{course_id}", owner=owner)


def test_the_helper_rejects_a_url_the_owner_cannot_use(two_students):
    owner, other, _ = two_students
    with pytest.raises(AssertionError, match="the owner cannot"):
        assert_not_visible(other, "/api/probe/typo", owner=owner)


# --- device tokens ----------------------------------------------------------


@pytest.fixture
def paired(db, people):
    token = new_device_token()
    device = Device(user_id=people["student"].id, name="Laptop", token_hash=hash_secret(token))
    db.add(device)
    db.commit()
    return token, device


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_a_device_token_identifies_its_owner(app, db, people, paired):
    token, device = paired
    assert token.startswith("rwd_") and device.token_hash != token
    response = make_client(app).get("/api/probe/device", headers=bearer(token))
    assert response.json() == {"userId": people["student"].id}
    db.refresh(device)
    assert device.last_seen_at is not None


def test_bad_device_credentials_are_refused(app, db, paired):
    token, device = paired
    client = make_client(app)
    for headers in (
        {},
        {"Authorization": token},
        {"Authorization": f"Basic {token}"},
        bearer("rwd_unknown"),
        bearer(token.removeprefix("rwd_")),
        bearer(device.token_hash),
    ):
        response = client.get("/api/probe/device", headers=headers)
        assert (response.status_code, code_of(response)) == (401, "not_signed_in"), headers


def test_a_revoked_token_stops_working(app, db, paired):
    token, device = paired
    device.revoked_at = datetime.now(UTC)
    db.commit()
    assert make_client(app).get("/api/probe/device", headers=bearer(token)).status_code == 401


def test_a_device_token_opens_nothing_else(app, paired):
    client = make_client(app)
    headers = bearer(paired[0])
    for method, url in (
        ("GET", "/api/auth/me"),
        ("GET", "/api/probe/students-only"),
        ("POST", "/api/probe/write"),
    ):
        assert client.request(method, url, headers=headers).status_code == 401
    assert writes == []


def test_a_browser_session_is_not_a_device(app, people):
    client = sign_in(app, people["student"])
    assert client.get("/api/probe/device").status_code == 401
