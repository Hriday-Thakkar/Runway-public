"""Shared setup for API tests: an app on a private database, signed-in clients and the
cross-user check every router needs.

    from tests.helpers import add_user, assert_not_visible, sign_in

    app, engine = make_app()
    with Session(engine) as db:
        a = add_user(db, "a@example.com")
        b = add_user(db, "b@example.com")
    ...  # create a row owned by A
    assert_not_visible(sign_in(app, b), f"/api/things/{id}", owner=sign_in(app, a))
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.config import Settings
from app.db import Base, get_db, make_engine
from app.main import create_app
from app.models import User

PASSWORD = "not-a-real-password"
_PASSWORD_HASH = hash_password(PASSWORD)


def make_app(**settings) -> tuple[FastAPI, Engine]:
    """The real app on an empty in-memory database."""
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    app = create_app(Settings(database_url="sqlite://", queue_mode="inline", **settings))

    def get_test_db() -> Iterator[Session]:
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = get_test_db
    return app, engine


def add_user(db: Session, email: str, role: str = "student", name: str = "Test Person") -> User:
    """A stored user whose password is `PASSWORD`. Commits."""
    user = User(email=email, password_hash=_PASSWORD_HASH, name=name, role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    db.expunge(user)
    return user


def make_client(app: FastAPI) -> TestClient:
    """A browser that is not signed in. HTTPS, so it sends the Secure cookie back."""
    return TestClient(app, base_url="https://testserver", raise_server_exceptions=False)


def sign_in(app: FastAPI, user: User) -> TestClient:
    """A client signed in as `user`, already sending the CSRF header."""
    client = make_client(app)
    response = client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = client.get("/api/auth/me").json()["csrfToken"]
    return client


def assert_not_visible(
    other_user: TestClient,
    url: str,
    *,
    method: str = "GET",
    json: object = None,
    owner: TestClient | None = None,
) -> None:
    """`other_user` must get 404 for someone else's `url`, never the data and never 403.

    Pass `owner` for a GET: it proves the URL exists, so a mistyped URL cannot pass. Do not pass
    it for a request that changes something, unless running it as the owner first is intended.
    """
    if owner is not None:
        seen = owner.request(method, url, json=json)
        assert seen.is_success, f"the owner cannot use {method} {url}: {seen.status_code}"
    response = other_user.request(method, url, json=json)
    assert response.status_code == 404, (
        f"{method} {url} by another user returned {response.status_code}, not 404"
    )
    error = response.json()
    assert set(error) == {"error"} and error["error"]["code"] == "not_found", response.text
