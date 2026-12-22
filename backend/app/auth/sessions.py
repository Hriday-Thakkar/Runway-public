"""Browser sessions. The cookie holds a random value; the database holds only its hash.

Nothing here commits.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.tokens import hash_secret, new_secret
from app.models import User, UserSession
from app.models.types import utcnow

COOKIE_NAME = "runway_session"
SESSION_LIFETIME = timedelta(days=7)


def create_session(db: Session, user: User) -> str:
    """Add a session for `user` and return the cookie value. Also drops their expired ones."""
    now = utcnow()
    db.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
    )
    value = new_secret()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_secret(value),
            csrf_token=new_secret(),
            expires_at=now + SESSION_LIFETIME,
        )
    )
    return value


def find_session(db: Session, cookie_value: str | None) -> UserSession | None:
    """The unexpired session for this cookie value, or None."""
    if not cookie_value:
        return None
    row = db.scalar(select(UserSession).where(UserSession.token_hash == hash_secret(cookie_value)))
    if row is None or row.expires_at <= utcnow():
        return None
    return row


def delete_session(db: Session, cookie_value: str | None) -> None:
    if cookie_value:
        db.execute(delete(UserSession).where(UserSession.token_hash == hash_secret(cookie_value)))


def set_session_cookie(response: Response, value: str, *, secure: bool) -> None:
    response.set_cookie(
        COOKIE_NAME,
        value,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, *, secure: bool) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", secure=secure, httponly=True, samesite="lax")
