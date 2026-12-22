"""Register, sign in, sign out, `me`, CSRF and rate limits (P3). SQLite, no model."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import ratelimit
from app.auth.sessions import COOKIE_NAME
from app.auth.tokens import hash_secret
from app.config import Settings
from app.errors import ApiError
from app.models import DecisionCard, Device, Sync, User, UserSession
from app.routers.auth import PASSWORD_MIN
from tests.helpers import PASSWORD, add_user, make_app, make_client, sign_in

NEW = {"email": "new@example.com", "password": PASSWORD, "name": "New Student"}


@pytest.fixture
def stack():
    app, engine = make_app()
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
def maya(db):
    return add_user(db, "maya@example.com", name="Maya Okafor")


@pytest.fixture
def client(app):
    return make_client(app)


def count(db, model) -> int:
    db.rollback()
    return db.scalar(select(func.count()).select_from(model))


def login(client, email, password=PASSWORD, **kwargs):
    return client.post("/api/auth/login", json={"email": email, "password": password}, **kwargs)


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    return error


# --- register ---------------------------------------------------------------


def test_register_creates_a_student_without_signing_in(client, db):
    response = client.post("/api/auth/register", json={**NEW, "email": "  New@Example.com "})
    assert response.status_code == 201
    assert "set-cookie" not in response.headers
    assert PASSWORD not in response.text and "argon2" not in response.text
    user = db.scalar(select(User))
    assert user.email == "new@example.com"
    assert user.password_hash.startswith("$argon2")
    assert response.json()["user"]["id"] == f"u_{user.id}"
    assert login(client, "NEW@example.com").status_code == 200


@pytest.mark.parametrize("extra", [{"role": "admin"}, {"role": "supporter"}, {"is_admin": True}])
def test_register_ignores_a_requested_role(client, db, extra):
    response = client.post("/api/auth/register", json={**NEW, **extra})
    assert response.json()["user"]["role"] == "student"
    assert db.scalar(select(User.role)) == "student"


def test_register_rejects_a_taken_email(client, db):
    assert client.post("/api/auth/register", json=NEW).status_code == 201
    again = client.post("/api/auth/register", json={**NEW, "email": "NEW@example.com"})
    assert assert_error(again, 400, "validation_failed")["fields"] == ["email"]
    assert count(db, User) == 1


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"email": "no-at-sign"}, "email"),
        ({"email": "a b@example.com"}, "email"),
        ({"email": "x" * 250 + "@example.com"}, "email"),
        ({"password": "short"}, "password"),
        ({"password": "x" * 129}, "password"),
        ({"name": "   "}, "name"),
        ({"name": "x" * 201}, "name"),
    ],
)
def test_register_validates_fields(client, db, change, field):
    response = client.post("/api/auth/register", json={**NEW, **change})
    assert assert_error(response, 400, "validation_failed")["fields"] == [field]
    assert count(db, User) == 0


def test_unencodable_text_is_rejected_not_a_crash(client):
    surrogates = "\\ud800" * PASSWORD_MIN
    body = f'{{"email":"a@example.com","password":"{surrogates}","name":"A"}}'
    response = client.post(
        "/api/auth/register", content=body, headers={"content-type": "application/json"}
    )
    assert response.status_code == 400, response.text


# --- login ------------------------------------------------------------------


def test_login_sets_a_locked_down_cookie(client, db, maya):
    response = login(client, maya.email)
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "student"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    parts = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite=lax", "path=/", "max-age=604800"} <= parts
    value = client.cookies[COOKIE_NAME]
    row = db.scalar(select(UserSession))
    assert row.token_hash == hash_secret(value) != value
    assert row.expires_at > datetime.now(UTC) + timedelta(days=6)


def test_public_url_is_an_address_without_a_trailing_slash():
    assert Settings.from_env({}).public_url == ""
    assert (
        Settings.from_env({"RUNWAY_PUBLIC_URL": "https://a.example/"}).public_url
        == "https://a.example"
    )
    with pytest.raises(ValueError):
        Settings.from_env({"RUNWAY_PUBLIC_URL": "a.example"})


def test_cookie_is_secure_unless_switched_off():
    assert Settings.from_env({}).cookie_secure is True
    assert Settings.from_env({"RUNWAY_COOKIE_SECURE": "False"}).cookie_secure is False
    with pytest.raises(ValueError):
        Settings.from_env({"RUNWAY_COOKIE_SECURE": "no"})
    app, engine = make_app(cookie_secure=False)
    with Session(engine) as db:
        user = add_user(db, "local@example.com")
    cookie = login(make_client(app), user.email).headers["set-cookie"].lower()
    assert "secure" not in cookie and "httponly" in cookie


def test_wrong_password_and_unknown_email_look_the_same(client, db, maya):
    wrong = assert_error(login(client, maya.email, "wrong-password"), 401, "invalid_credentials")
    unknown = assert_error(login(client, "nobody@example.com"), 401, "invalid_credentials")
    assert wrong["message"] == unknown["message"]
    assert count(db, UserSession) == 0


def test_an_account_without_a_password_cannot_log_in(client, db):
    db.add(User(email="oauth@example.com", name="O"))
    db.commit()
    assert_error(login(client, "oauth@example.com"), 401, "invalid_credentials")


def test_a_planted_cookie_is_never_adopted(client, app, db, maya):
    client.cookies.set(COOKIE_NAME, "known", domain="testserver.local")
    response = login(client, maya.email)
    value = response.headers["set-cookie"].split("=", 1)[1].split(";")[0]
    assert value != "known"
    planted = make_client(app)
    planted.cookies.set(COOKIE_NAME, "known")
    assert_error(planted.get("/api/auth/me"), 401, "not_signed_in")


def test_logging_in_again_ends_the_old_session(app, db, maya):
    client = sign_in(app, maya)
    old = client.cookies[COOKIE_NAME]
    assert login(client, maya.email).status_code == 200
    stale = make_client(app)
    stale.cookies.set(COOKIE_NAME, old)
    assert_error(stale.get("/api/auth/me"), 401, "not_signed_in")
    assert count(db, UserSession) == 1


def test_a_form_post_cannot_log_in(client, maya):
    """A cross-site form can send text, but not `application/json`."""
    body = f'{{"email":"{maya.email}","password":"{PASSWORD}"}}'
    response = client.post("/api/auth/login", content=body, headers={"content-type": "text/plain"})
    assert response.status_code == 400
    assert "set-cookie" not in response.headers


def test_passwords_and_secrets_are_not_logged(client, db, maya, caplog):
    caplog.set_level(logging.DEBUG)
    login(client, maya.email)
    csrf = client.get("/api/auth/me").json()["csrfToken"]
    login(client, maya.email, "wrong-but-secret")
    ours = "\n".join(
        record.getMessage() for record in caplog.records if record.name.startswith("app")
    )
    for secret in (PASSWORD, "wrong-but-secret", csrf, client.cookies[COOKIE_NAME]):
        assert secret not in ours


# --- me ---------------------------------------------------------------------


def test_me_needs_a_session(client):
    assert_error(client.get("/api/auth/me"), 401, "not_signed_in")
    client.cookies.set(COOKIE_NAME, "made-up")
    assert_error(client.get("/api/auth/me"), 401, "not_signed_in")


def test_me_shape_for_a_new_account(app, maya):
    response = sign_in(app, maya).get("/api/auth/me")
    body = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert body["user"] == {
        "id": f"u_{maya.id}",
        "name": "Maya Okafor",
        "initials": "MO",
        "role": "student",
        "timezone": "America/Chicago",
    }
    assert len(body["csrfToken"]) >= 32
    assert body["sync"] == {"state": "extension_missing", "lastSyncAt": None}
    assert body["needsYouCount"] == 0


def test_me_sync_and_bell_count_only_the_callers_rows(app, db, maya):
    other = add_user(db, "other@example.com")
    when = datetime(2026, 11, 30, 15, 12, tzinfo=UTC)
    db.add(Sync(user_id=maya.id, payload_hash="a", status="done", received_at=when))
    db.add(Sync(user_id=other.id, payload_hash="b", received_at=when + timedelta(hours=1)))
    cards = [
        (maya, "question", "open"),
        (maya, "change", "applied"),
        (maya, "question", "answered"),
        (maya, "change", "undone"),
        (maya, "change", "reverted"),
        (maya, "update", "applied"),
        (other, "question", "open"),
    ]
    for owner, kind, state in cards:
        db.add(DecisionCard(user_id=owner.id, kind=kind, state=state, title="t"))
    db.commit()

    body = sign_in(app, maya).get("/api/auth/me").json()
    assert body["sync"] == {"state": "synced", "lastSyncAt": "2026-11-30T09:12:00-06:00"}
    assert body["needsYouCount"] == 2
    assert sign_in(app, other).get("/api/auth/me").json()["sync"]["state"] == "syncing"


def test_a_paired_device_is_not_missing_the_extension(app, db, maya):
    db.add(Device(user_id=maya.id, name="Laptop", token_hash="h"))
    db.commit()
    assert sign_in(app, maya).get("/api/auth/me").json()["sync"]["state"] == "synced"
    db.query(Device).update({"revoked_at": datetime.now(UTC)})
    db.commit()
    assert sign_in(app, maya).get("/api/auth/me").json()["sync"]["state"] == "extension_missing"


def test_an_expired_session_is_refused(app, db, maya):
    client = sign_in(app, maya)
    db.query(UserSession).update({"expires_at": datetime.now(UTC) - timedelta(seconds=1)})
    db.commit()
    assert_error(client.get("/api/auth/me"), 401, "not_signed_in")


# --- logout and CSRF --------------------------------------------------------


def test_logout_ends_the_session_and_can_be_repeated(app, db, maya):
    client = sign_in(app, maya)
    value = client.cookies[COOKIE_NAME]
    response = client.post("/api/auth/logout")
    assert response.status_code == 200
    assert f'{COOKIE_NAME}=""' in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert count(db, UserSession) == 0
    replay = make_client(app)
    replay.cookies.set(COOKIE_NAME, value)
    assert_error(replay.get("/api/auth/me"), 401, "not_signed_in")
    assert client.post("/api/auth/logout").status_code == 200


def test_logout_without_a_cookie_leaves_the_browser_alone(client):
    """A cross-site form post arrives without the Lax cookie; it must not sign anyone out."""
    response = client.post("/api/auth/logout")
    assert response.status_code == 200
    assert "set-cookie" not in response.headers


def test_logout_clears_a_dead_cookie(client):
    client.cookies.set(COOKIE_NAME, "expired-or-unknown")
    assert "Max-Age=0" in client.post("/api/auth/logout").headers["set-cookie"]


@pytest.mark.parametrize("header", [None, "", "wrong", "another-user"])
def test_logout_needs_this_sessions_csrf_token(app, db, maya, header):
    other = sign_in(app, add_user(db, "other@example.com"))
    client = sign_in(app, maya)
    if header is None:
        del client.headers["X-CSRF-Token"]
    elif header == "another-user":
        client.headers["X-CSRF-Token"] = other.headers["X-CSRF-Token"]
    else:
        client.headers["X-CSRF-Token"] = header
    assert_error(client.post("/api/auth/logout"), 403, "csrf_failed")
    assert client.get("/api/auth/me").status_code == 200
    assert count(db, UserSession) == 2


# --- rate limits ------------------------------------------------------------


def test_guessing_a_password_is_limited(client, maya):
    for _ in range(ratelimit.LOGIN_PER_ACCOUNT.attempts):
        assert login(client, maya.email, "wrong-password").status_code == 401
    # Even the right password now, so the limit does not reveal which guess was right.
    response = login(client, maya.email)
    assert_error(response, 429, "rate_limited")
    assert 0 < int(response.headers["retry-after"]) <= ratelimit.LOGIN_PER_ACCOUNT.seconds
    assert login(client, "Maya@Example.com ").status_code == 429


def test_the_account_limit_follows_the_account_not_the_spelling(app, client, maya):
    """MySQL ignores accents, so several spellings can reach one account."""
    login(client, maya.email, "wrong-password")
    keys = {key for name, key in app.state.rate_limiter._hits if name == "login_account"}
    assert keys == {f"testclient user:{maya.id}"}


def test_a_good_login_clears_the_account_count(client, maya):
    for _ in range(3):
        for _ in range(ratelimit.LOGIN_PER_ACCOUNT.attempts - 1):
            login(client, maya.email, "wrong-password")
        assert login(client, maya.email).status_code == 200


def test_trying_many_accounts_is_limited(client):
    statuses = [
        login(client, f"nobody{n}@example.com").status_code
        for n in range(ratelimit.LOGIN_PER_ADDRESS.attempts + 1)
    ]
    assert statuses[-2:] == [401, 429]


def test_register_is_limited(client):
    for n in range(ratelimit.REGISTER_PER_ADDRESS.attempts):
        body = {**NEW, "email": f"n{n}@example.com"}
        assert client.post("/api/auth/register", json=body).status_code == 201
    assert_error(client.post("/api/auth/register", json=NEW), 429, "rate_limited")


def test_the_window_slides_and_old_keys_are_swept(monkeypatch):
    now = [0.0]
    limiter = ratelimit.RateLimiter(clock=lambda: now[0])
    limit = ratelimit.Limit("t", 2, 60)
    limiter.hit(limit, "a")
    now[0] = 30
    limiter.hit(limit, "a")
    with pytest.raises(ApiError) as refused:
        limiter.hit(limit, "a")
    assert refused.value.headers == {"Retry-After": "30"}
    now[0] = 60
    limiter.hit(limit, "a")
    monkeypatch.setattr(ratelimit, "SWEEP_AT", 1)
    now[0] = 1000
    limiter.hit(limit, "b")
    assert list(limiter._hits) == [("t", "b")]
