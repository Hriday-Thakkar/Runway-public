"""Register, sign in, sign out and "who am I" (docs/api-contract.md section 3.1)."""

from __future__ import annotations

import re
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import ratelimit
from app.auth.csrf import check_csrf
from app.auth.dependencies import current_session, current_user
from app.auth.passwords import hash_password, verify_password
from app.auth.sessions import (
    COOKIE_NAME,
    clear_session_cookie,
    create_session,
    delete_session,
    find_session,
    set_session_cookie,
)
from app.db import get_db
from app.errors import ApiError
from app.models import User, UserSession, repo

router = APIRouter(prefix="/auth", tags=["auth"])

PASSWORD_MIN = 8
PASSWORD_MAX = 128
EMAIL_MAX = 254
# Deliberately loose: one "@", something on each side, a dot in the domain, no spaces.
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
# `syncs.status` values that mean the worker has not finished.
_UNFINISHED_SYNC = ("queued", "running")

# Verified when there is no real hash, so an unknown address takes as long as a wrong password.
_DUMMY_HASH = hash_password("no account has this password")


def _normalise_email(value: str) -> str:
    return value.strip().lower()


class RegisterBody(BaseModel):
    # Anything else in the body, such as "role", is ignored.
    email: str
    password: Annotated[str, StringConstraints(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = _normalise_email(value)
        if len(value) > EMAIL_MAX or not _EMAIL.fullmatch(value):
            raise ValueError("not an email address")
        return value


class LoginBody(BaseModel):
    # Only length limits here: a rule about the shape would say which addresses cannot exist.
    email: Annotated[str, StringConstraints(max_length=EMAIL_MAX)]
    password: Annotated[str, StringConstraints(max_length=PASSWORD_MAX)]


def _initials(name: str) -> str:
    words = name.split()
    if not words:
        return ""
    ends = [words[0]] if len(words) == 1 else [words[0], words[-1]]
    return "".join(word[0] for word in ends).upper()


def _user_json(user: User) -> dict:
    body = {
        "id": f"u_{user.id}",
        "name": user.name,
        "initials": _initials(user.name),
        "role": user.role,
        "timezone": user.timezone,
    }
    optional = {"year": user.year, "major": user.major}
    return body | {key: value for key, value in optional.items() if value}


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _email_unavailable() -> ApiError:
    return ApiError(
        400,
        "validation_failed",
        "That email can't be used. If you have an account, sign in instead.",
        fields=["email"],
    )


@router.post("/register", status_code=201)
def register(body: RegisterBody, request: Request, db: Session = Depends(get_db)) -> dict:
    """Create a student account. It does not sign in; call `login` next."""
    request.app.state.rate_limiter.hit(ratelimit.REGISTER_PER_ADDRESS, _client_address(request))
    if db.scalar(select(User.id).where(User.email == body.email)) is not None:
        raise _email_unavailable()
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        name=body.name,
        role="student",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # another request took the address first
        db.rollback()
        raise _email_unavailable() from None
    return {"user": _user_json(user)}


@router.post("/login")
def login(
    body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)
) -> dict:
    limiter = request.app.state.rate_limiter
    address = _client_address(request)
    email = _normalise_email(body.email)
    limiter.hit(ratelimit.LOGIN_PER_ADDRESS, address)

    user = db.scalar(select(User).where(User.email == email))
    # Counted by account when there is one: MySQL matches other spellings (accents) to it too.
    account_key = f"{address} user:{user.id}" if user else f"{address} {email}"
    limiter.hit(ratelimit.LOGIN_PER_ACCOUNT, account_key)

    stored = user.password_hash if user else None
    matches = verify_password(stored or _DUMMY_HASH, body.password)
    if user is None or stored is None or not matches:
        raise ApiError(401, "invalid_credentials", "That email and password don't match.")
    limiter.reset(ratelimit.LOGIN_PER_ACCOUNT, account_key)

    # Never reuse a session value the browser arrived with.
    delete_session(db, request.cookies.get(COOKIE_NAME))
    value = create_session(db, user)
    db.commit()
    set_session_cookie(response, value, secure=request.app.state.settings.cookie_secure)
    response.headers["Cache-Control"] = "no-store"
    return {"user": _user_json(user)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """End the session. Succeeds when there is none, so it can be repeated."""
    value = request.cookies.get(COOKIE_NAME)
    session = find_session(db, value)
    if session is not None:
        check_csrf(request, session.csrf_token)
        delete_session(db, value)
        db.commit()
    # Only when the browser sent one: a cross-site post arrives without it, and must not be able
    # to sign the user out.
    if value is not None:
        clear_session_cookie(response, secure=request.app.state.settings.cookie_secure)
    return {"ok": True}


def _sync_status(user: User, db: Session) -> dict:
    sync = repo.latest_sync(user.id, db)
    if sync is None:
        state = "synced" if repo.list_devices(user.id, db) else "extension_missing"
        return {"state": state, "lastSyncAt": None}
    try:
        zone = ZoneInfo(user.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    state = "syncing" if sync.status in _UNFINISHED_SYNC else "synced"
    return {"state": state, "lastSyncAt": sync.received_at.astimezone(zone).isoformat()}


@router.get("/me")
def me(
    response: Response,
    user: User = Depends(current_user),
    session: UserSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {
        "user": _user_json(user),
        "csrfToken": session.csrf_token,
        "sync": _sync_status(user, db),
        "needsYouCount": len(repo.list_needs_you(user.id, db)),
    }
