"""`GET /health` and the shared error shape. Needs no MySQL, Redis or model."""

import pytest
from fastapi import APIRouter
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app import main
from app.auth.csrf import csrf_guard
from app.config import Settings
from app.errors import ApiError

# Nothing listens on port 1, so connections are refused at once.
DEAD_REDIS = "redis://127.0.0.1:1/0"
DEAD_MYSQL = "mysql+pymysql://user@127.0.0.1:1/runway"


def make_client(**overrides) -> TestClient:
    settings = Settings(**{"database_url": "sqlite://", "queue_mode": "inline", **overrides})
    return TestClient(main.create_app(settings), raise_server_exceptions=False)


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status
    body = response.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert error["code"] == code
    assert error["message"]
    assert error["requestId"].startswith("req_")
    return error


def test_health_ok():
    response = make_client().get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "queue": "inline"}


@pytest.mark.parametrize(
    ("overrides", "database", "queue"),
    [
        ({"database_url": DEAD_MYSQL}, "error", "inline"),
        ({"queue_mode": "redis", "redis_url": DEAD_REDIS}, "ok", "error"),
        ({"queue_mode": "redis", "redis_url": "not-a-url"}, "ok", "error"),
        (
            {"database_url": DEAD_MYSQL, "queue_mode": "redis", "redis_url": DEAD_REDIS},
            "error",
            "error",
        ),
    ],
)
def test_health_reports_what_failed(overrides, database, queue, caplog):
    response = make_client(**overrides).get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": database, "queue": queue}
    assert "hunter2" not in response.text + caplog.text


@pytest.mark.parametrize("path", ["/nope", "/" + "a" * 5000, "/api/health"])
def test_unknown_path(path):
    assert_error(make_client().get(path), 404, "not_found")


def test_wrong_method():
    response = make_client().post("/health")
    assert_error(response, 405, "method_not_allowed")
    assert response.headers["allow"] == "GET"


class Credentials(BaseModel):
    email: str
    pin: int


@pytest.fixture
def client_with_routes(monkeypatch) -> TestClient:
    """An app with a made-up router, added the way a teammate would add one."""
    router = APIRouter()

    @router.post("/echo")
    def echo(body: Credentials):
        return {}

    @router.get("/conflict")
    def conflict():
        raise ApiError(409, "plan_conflict", "Your plan changed.")

    @router.get("/boom")
    def boom():
        raise RuntimeError("internal detail hunter2")

    monkeypatch.setattr(main, "ROUTERS", [router])
    client = make_client()
    # These test routing and errors; CSRF is tested in test_access.py.
    client.app.dependency_overrides[csrf_guard] = lambda: None
    return client


def test_routers_are_served_under_api(client_with_routes):
    ok = client_with_routes.post("/api/echo", json={"email": "a@example.com", "pin": 1})
    assert ok.status_code == 200
    assert_error(client_with_routes.get("/conflict"), 404, "not_found")


def test_api_error_keeps_its_code_and_message(client_with_routes):
    error = assert_error(client_with_routes.get("/api/conflict"), 409, "plan_conflict")
    assert error["message"] == "Your plan changed."


def test_bad_input_lists_field_names_only(client_with_routes):
    response = client_with_routes.post("/api/echo", json={"pin": "hunter2"})
    error = assert_error(response, 400, "validation_failed")
    assert error["fields"] == ["email", "pin"]
    assert "hunter2" not in response.text


def test_broken_json(client_with_routes):
    response = client_with_routes.post(
        "/api/echo", content=b"{bad", headers={"content-type": "application/json"}
    )
    assert assert_error(response, 400, "validation_failed")["fields"] == []


def test_crash_hides_the_details_and_logs_the_request_id(client_with_routes, caplog):
    response = client_with_routes.get("/api/boom")
    error = assert_error(response, 500, "internal_error")
    assert "hunter2" not in response.text
    assert error["requestId"] in caplog.text
