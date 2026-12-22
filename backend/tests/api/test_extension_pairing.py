"""Pair: pairing codes, device tokens, the devices list, revoking and the extension status."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.tokens import hash_secret
from app.models import Device, PairCode, Sync
from app.models.types import utcnow
from app.routers import extension
from app.routers import ingest as ingest_router
from tests.helpers import add_user, make_app, make_client, sign_in

DATA = Path(__file__).resolve().parents[3] / "data" / "synthetic"
BASELINE = (DATA / "sync_01_baseline.json").read_text()


@pytest.fixture
def stack(monkeypatch):
    monkeypatch.setattr(ingest_router, "enqueue", lambda *_args: None)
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
    return add_user(db, "maya@example.com")


@pytest.fixture
def browser(app, maya):
    return sign_in(app, maya)


def new_code(browser) -> str:
    response = browser.post("/api/extension/pair-code")
    assert response.status_code == 201, response.text
    return response.json()["code"]


def pair(app, code: str, name: str = "Chrome on MacBook", **extra):
    return make_client(app).post(
        "/api/extension/pair", json={"code": code, "deviceName": name, **extra}
    )


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def error_without_id(response) -> dict:
    body = response.json()
    del body["error"]["requestId"]
    return body


# ----- the whole flow ------------------------------------------------------------------------
def test_pairing_flow_end_to_end(app, browser):
    response = browser.post("/api/extension/pair-code")
    body = response.json()
    assert response.status_code == 201
    assert len(body["code"]) == 9 and body["code"][4] == "-"
    expires = datetime.fromisoformat(body["expiresAt"])
    assert timedelta(minutes=9) < expires - utcnow() <= timedelta(minutes=10)

    paired = pair(app, body["code"])
    assert paired.status_code == 200
    token = paired.json()["deviceToken"]
    assert token.startswith("rwd_") and len(token) > 40

    listed = browser.get("/api/extension/devices").json()
    devices = listed["devices"]
    assert [d["name"] for d in devices] == ["Chrome on MacBook"]
    assert devices[0]["id"].startswith("dv_")
    assert listed["latestSyncId"] is None  # nothing synced yet

    client = make_client(app)
    status = client.get("/api/extension/status", headers=bearer(token)).json()
    assert status == {
        "device": {"id": devices[0]["id"], "name": "Chrome on MacBook"},
        "sync": {"state": "synced", "lastSyncAt": None},
    }
    sync = client.post("/api/ingest/sync", content=BASELINE, headers=bearer(token))
    assert sync.status_code == 202
    # The Connect screen follows the newest sync (F6/S5).
    latest = browser.get("/api/extension/devices").json()["latestSyncId"]
    assert latest == sync.json()["syncId"]
    status = client.get("/api/extension/status", headers=bearer(token)).json()
    assert status["sync"]["state"] == "syncing" and status["sync"]["lastSyncAt"]


def test_codes_are_forgiving_to_type(app, browser):
    code = new_code(browser)
    assert pair(app, code.lower().replace("-", " ")).status_code == 200


def test_the_code_alphabet_has_no_look_alikes_and_enough_codes():
    assert not set("01OIL") & set(extension.CODE_ALPHABET)
    assert len(extension.CODE_ALPHABET) ** extension.CODE_LENGTH > 8e11  # about 39.6 bits


# ----- what is stored ------------------------------------------------------------------------
def test_only_hashes_are_stored(app, browser, db):
    code = new_code(browser)
    token = pair(app, code).json()["deviceToken"]
    plain = {code, code.replace("-", ""), token}
    stored = [r.code_hash for r in db.scalars(select(PairCode))]
    stored += [r.token_hash for r in db.scalars(select(Device))]
    assert stored and not plain & set(stored)
    assert hash_secret(token) in stored and hash_secret(code.replace("-", "")) in stored


def test_codes_and_tokens_are_never_logged(app, browser, caplog):
    caplog.set_level(logging.DEBUG)
    code = new_code(browser)
    token = pair(app, code).json()["deviceToken"]
    pair(app, code)  # a failure, too
    assert code not in caplog.text and code.replace("-", "") not in caplog.text
    assert token not in caplog.text


# ----- codes that do not work ----------------------------------------------------------------
def test_used_expired_unknown_and_malformed_codes_look_the_same(app, browser, monkeypatch):
    used = new_code(browser)
    assert pair(app, used).status_code == 200
    expired = new_code(browser)
    unknown = "ABCD-EFGH"
    responses = [pair(app, used), pair(app, unknown), pair(app, "not a code!")]
    later = utcnow() + timedelta(minutes=11)
    monkeypatch.setattr(extension, "utcnow", lambda: later)
    responses.append(pair(app, expired))
    assert {r.status_code for r in responses} == {400}
    bodies = [error_without_id(r) for r in responses]
    assert all(b == bodies[0] for b in bodies)
    assert bodies[0]["error"]["code"] == "invalid_pair_code"


def test_a_new_code_cancels_the_unused_old_one(app, browser):
    first = new_code(browser)
    second = new_code(browser)
    assert pair(app, first).status_code == 400
    assert pair(app, second).status_code == 200


def test_too_many_attempts_are_rate_limited(app):
    client = make_client(app)
    for _ in range(extension.PAIR_PER_ADDRESS.attempts):
        assert (
            client.post(
                "/api/extension/pair", json={"code": "ABCD-EFGH", "deviceName": "x"}
            ).status_code
            == 400
        )
    response = client.post("/api/extension/pair", json={"code": "ABCD-EFGH", "deviceName": "x"})
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    assert response.json()["error"]["code"] == "rate_limited"


@pytest.mark.parametrize("name", ["", "   ", "x" * 101, None, 7])
def test_bad_device_names_are_refused(app, browser, name):
    response = pair(app, new_code(browser), name=name)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_failed"


def test_device_names_are_stored_as_text(app, browser):
    name = "<b>My laptop</b> <script>x</script>"
    pair(app, new_code(browser), name=name)
    assert browser.get("/api/extension/devices").json()["devices"][0]["name"] == name


def test_a_user_id_in_the_body_is_ignored(app, browser, db, maya):
    other = add_user(db, "other@example.com")
    pair(app, new_code(browser), userId=other.id, user_id=other.id)
    assert [d.user_id for d in db.scalars(select(Device))] == [maya.id]


def test_pairing_needs_no_csrf_token(app, browser, db):
    code = new_code(browser)
    without = sign_in(app, add_user(db, "x@example.com"))
    del without.headers["X-CSRF-Token"]
    assert (
        without.post("/api/extension/pair", json={"code": code, "deviceName": "Laptop"}).status_code
        == 200
    )


# ----- who may do what -----------------------------------------------------------------------
def test_creating_codes_needs_a_student_and_the_csrf_header(app, db, browser):
    assert make_client(app).post("/api/extension/pair-code").status_code == 401
    supporter = sign_in(app, add_user(db, "sup@example.com", role="supporter"))
    assert supporter.post("/api/extension/pair-code").status_code == 403
    no_csrf = sign_in(app, add_user(db, "s2@example.com"))
    del no_csrf.headers["X-CSRF-Token"]
    response = no_csrf.post("/api/extension/pair-code")
    assert (response.status_code, response.json()["error"]["code"]) == (403, "csrf_failed")


def test_a_device_token_reaches_only_ingest_and_status(app, browser):
    token = pair(app, new_code(browser)).json()["deviceToken"]
    device_id = browser.get("/api/extension/devices").json()["devices"][0]["id"]
    client = make_client(app)
    for method, url in (
        ("GET", "/api/auth/me"),
        ("GET", "/api/extension/devices"),
        ("DELETE", f"/api/extension/devices/{device_id}"),
        ("POST", "/api/extension/pair-code"),
    ):
        assert client.request(method, url, headers=bearer(token)).status_code in (401, 403)
    assert client.get("/api/extension/status", headers=bearer(token)).status_code == 200
    assert (
        client.post("/api/ingest/sync", content=BASELINE, headers=bearer(token)).status_code == 202
    )


def test_status_needs_a_device_token(app, browser):
    assert make_client(app).get("/api/extension/status").status_code == 401
    assert browser.get("/api/extension/status").status_code == 401


# ----- revoking ------------------------------------------------------------------------------
def test_revoking_stops_the_token_at_once(app, browser):
    token = pair(app, new_code(browser)).json()["deviceToken"]
    device_id = browser.get("/api/extension/devices").json()["devices"][0]["id"]
    assert browser.delete(f"/api/extension/devices/{device_id}").status_code == 204
    assert browser.delete(f"/api/extension/devices/{device_id}").status_code == 204  # again
    client = make_client(app)
    assert (
        client.post("/api/ingest/sync", content=BASELINE, headers=bearer(token)).status_code == 401
    )
    assert client.get("/api/extension/status", headers=bearer(token)).status_code == 401
    assert browser.get("/api/extension/devices").json()["devices"] == []


def test_another_students_device_is_not_found(app, db, browser):
    token = pair(app, new_code(browser)).json()["deviceToken"]
    device_id = browser.get("/api/extension/devices").json()["devices"][0]["id"]
    other = sign_in(app, add_user(db, "other@example.com"))
    response = other.delete(f"/api/extension/devices/{device_id}")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "not_found")
    assert other.get("/api/extension/devices").json()["devices"] == []
    client = make_client(app)
    assert client.get("/api/extension/status", headers=bearer(token)).status_code == 200


@pytest.mark.parametrize("device_id", ["dv_999", "999", "dv_x", "dv_" + "9" * 30, "-1"])
def test_unknown_device_ids_are_not_found(browser, device_id):
    assert browser.delete(f"/api/extension/devices/{device_id}").status_code == 404


def test_revoking_does_not_lose_finished_syncs(app, browser, db):
    token = pair(app, new_code(browser)).json()["deviceToken"]
    make_client(app).post(
        "/api/ingest/sync", content=json.dumps(json.loads(BASELINE)), headers=bearer(token)
    )
    device_id = browser.get("/api/extension/devices").json()["devices"][0]["id"]
    browser.delete(f"/api/extension/devices/{device_id}")
    sync = db.scalar(select(Sync))
    assert sync is not None and sync.device_id == int(device_id.removeprefix("dv_"))
