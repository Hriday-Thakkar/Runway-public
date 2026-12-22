"""Who is calling: a signed-in browser (cookie) or a paired extension (bearer token)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.sessions import COOKIE_NAME, find_session
from app.auth.tokens import DEVICE_TOKEN_PREFIX, hash_secret
from app.db import get_db
from app.errors import ApiError
from app.models import Device, User, UserSession
from app.models.accounts import ROLES
from app.models.types import utcnow


def not_signed_in() -> ApiError:
    return ApiError(401, "not_signed_in", "Please sign in.")


def current_session(request: Request, db: Session = Depends(get_db)) -> UserSession:
    session = find_session(db, request.cookies.get(COOKIE_NAME))
    if session is None:
        raise not_signed_in()
    return session


def current_user(
    session: UserSession = Depends(current_session), db: Session = Depends(get_db)
) -> User:
    user = db.get(User, session.user_id)
    if user is None:
        raise not_signed_in()
    return user


def require_role(*roles: str) -> Callable[..., User]:
    """A dependency that returns the signed-in user only if their role is one of `roles`.

    This checks the role and nothing else: a route must still scope its queries by user.
    """
    if not roles or not set(roles) <= set(ROLES):
        raise ValueError(f"roles must be among {ROLES}")

    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "wrong_role", "Your account can't do that.")
        return user

    return check


def require_device(request: Request, db: Session = Depends(get_db)) -> Device:
    """The paired device named by `Authorization: Bearer rwd_...`; `device.user_id` is whose.

    Only `POST /api/ingest/sync`, `POST /api/ingest/files` and `GET /api/extension/status` may use
    this. Records
    `last_seen_at` and commits, so call it before writing anything else.
    """
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token.startswith(DEVICE_TOKEN_PREFIX):
        raise not_signed_in()
    device = db.scalar(select(Device).where(Device.token_hash == hash_secret(token)))
    if device is None or device.revoked_at is not None:
        raise not_signed_in()
    device.last_seen_at = utcnow()
    db.commit()
    return device
