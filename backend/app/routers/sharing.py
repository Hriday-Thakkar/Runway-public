"""What the student shares and with whom (docs/api-contract.md 3.7), and accepting an invite.

- `GET /api/sharing` (student): supporters, pending invites, the view log, what is never shareable.
- `POST /api/sharing/invites` (student): `{ email | null, relationship, scopes }`. No email is sent;
  the response carries a short code ("K7QM4-XPA9R") and a link with it, for the student to pass on.
  Only the code's hash is stored, so it is shown once. It works once and for `INVITE_DAYS` days.
  `email`, when given, means only that address can use it. `status` is always shared; `grades` is a
  separate opt-in.
- `PATCH /api/sharing/supporters/{id}` (student): change the scopes of an active share.
- `DELETE /api/sharing/supporters/{id}` (student): stop sharing (or cancel a pending invite). The
  share row stays, revoked, so the log keeps "You stopped sharing with Mom". Repeating it is 200.
- `POST /api/invites/{code}/accept` (public; the code is the credential): a signed-in supporter
  links their account, or someone not signed in creates a supporter account (and is signed in).
  The code is read without case, spaces or the dash. Unknown, used, expired, revoked and not-yours
  codes are all the same 404.

Other students' shares look missing (404). Supporters cannot reach any of these but accept.
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, StringConstraints, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import ratelimit
from app.auth.dependencies import require_role
from app.auth.passwords import hash_password
from app.auth.sessions import COOKIE_NAME, create_session, find_session, set_session_cookie
from app.auth.tokens import (
    format_invite_code,
    hash_secret,
    new_invite_code,
    normalize_invite_code,
)
from app.builders.common import initials
from app.builders.sharing import INVITE_DAYS, invite_view, ordered, parse_id, sharing_view
from app.db import get_db
from app.errors import ApiError
from app.models import Share, User, ViewLogEntry, repo
from app.models.sharing import RELATIONSHIPS, SCOPES
from app.models.types import utcnow

router = APIRouter(tags=["sharing"])

Student = Annotated[User, Depends(require_role("student"))]
Db = Annotated[Session, Depends(get_db)]

EMAIL_MAX = 254
PASSWORD_MIN = 8
PASSWORD_MAX = 128
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _not_found() -> ApiError:
    return ApiError(404, "not_found", "We couldn't find that.")


def _bad(*fields: str) -> ApiError:
    return ApiError(400, "validation_failed", "That request wasn't valid.", fields=list(fields))


def _clean_scopes(scopes: list[str]) -> list[str]:
    """Known scopes only, in the usual order. `status` is the base: it is always part of a share."""
    if not scopes or not set(scopes) <= set(SCOPES) or "status" not in scopes:
        raise _bad("scopes")
    return ordered(scopes)


class InviteBody(BaseModel):
    email: str | None = None
    relationship: str
    scopes: list[str]

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if len(value) > EMAIL_MAX or not _EMAIL.fullmatch(value):
            raise ValueError("not an email address")
        return value


class ScopesBody(BaseModel):
    scopes: list[str]


@router.get("/sharing")
def get_sharing(user: Student, db: Db) -> dict:
    return sharing_view(user, db)


@router.post("/sharing/invites", status_code=201)
def create_invite(body: InviteBody, request: Request, user: Student, db: Db) -> dict:
    request.app.state.rate_limiter.hit(ratelimit.INVITES_PER_USER, str(user.id))
    if body.relationship not in RELATIONSHIPS:
        raise _bad("relationship")
    code = new_invite_code()
    share = Share(
        student_id=user.id,
        invite_email=body.email,
        relationship=body.relationship,
        scopes=_clean_scopes(body.scopes),
        status="pending",
        invite_token_hash=hash_secret(code),
    )
    db.add(share)
    db.commit()
    base = request.app.state.settings.public_url or str(request.base_url).rstrip("/")
    shown = format_invite_code(code)
    return invite_view(share, f"{base}/join/{shown}", shown, user.timezone)


def _own_share(user: User, db: Session, share_id: str, *prefixes: str) -> Share:
    number = parse_id(share_id, *prefixes)
    share = None if number is None else repo.get_share(user.id, db, number)
    if share is None:
        raise _not_found()
    return share


@router.patch("/sharing/supporters/{share_id}")
def change_scopes(share_id: str, body: ScopesBody, user: Student, db: Db) -> dict:
    share = _own_share(user, db, share_id, "sp")
    if share.status != "active":
        raise _not_found()
    share.scopes = _clean_scopes(body.scopes)
    db.commit()
    return sharing_view(user, db)


@router.delete("/sharing/supporters/{share_id}")
def stop_sharing(share_id: str, user: Student, db: Db) -> dict:
    share = _own_share(user, db, share_id, "sp", "inv")
    # "inv_" names a pending invite and "sp_" a supporter; an id of the wrong kind is not found.
    if share_id.startswith("inv_") != (share.status == "pending") and share.status != "revoked":
        raise _not_found()
    if share.status != "revoked":
        was_active = share.status == "active"
        share.status = "revoked"
        share.revoked_at = utcnow()
        share.invite_token_hash = None  # a pending link stops working
        if was_active:
            db.add(ViewLogEntry(share_id=share.id, event="revoked"))
        db.commit()
    return sharing_view(user, db)


# --- the supporter accepts ---------------------------------------------------------------------


class AcceptBody(BaseModel):
    """Needed only when not signed in: the account to create."""

    email: str | None = None
    password: (
        Annotated[str, StringConstraints(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)] | None
    ) = None
    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
        | None
    ) = None


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/invites/{token}/accept")
def accept_invite(
    token: str,  # the invite code, as typed
    request: Request,
    response: Response,
    db: Db,
    body: AcceptBody | None = None,
) -> dict:
    request.app.state.rate_limiter.hit(ratelimit.INVITE_PER_ADDRESS, _address(request))
    code = normalize_invite_code(token)
    # A link made before codes carried a long random token: still read it as it is.
    share = db.scalar(
        select(Share).where(
            Share.invite_token_hash == hash_secret(code or token),
            Share.status == "pending",
            Share.created_at > utcnow() - timedelta(days=INVITE_DAYS),
        )
    )
    if share is None:
        raise _not_found()
    student = db.get(User, share.student_id)
    if student is None:
        raise _not_found()

    session = find_session(db, request.cookies.get(COOKIE_NAME))
    signed_in = None if session is None else db.get(User, session.user_id)
    created = False
    if signed_in is not None:
        if signed_in.role != "supporter":
            raise ApiError(403, "wrong_role", "Sign out, then open the invite link again.")
        supporter = signed_in
    else:
        if body is None or not (body.email and body.password and body.name):
            raise _bad("email", "password", "name")
        email = body.email.strip().lower()
        if len(email) > EMAIL_MAX or not _EMAIL.fullmatch(email):
            raise _bad("email")
        supporter = User(
            email=email,
            password_hash=hash_password(body.password),
            name=body.name,
            role="supporter",
        )
        created = True

    # An invite made for an address belongs to that address; anyone else gets the plain 404.
    if share.invite_email is not None and supporter.email.lower() != share.invite_email:
        raise _not_found()

    if created:
        db.add(supporter)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise ApiError(
                400,
                "validation_failed",
                "That email can't be used. If you have an account, sign in first.",
                fields=["email"],
            ) from None
    elif repo.get_active_share(supporter.id, db, student.id) is not None:
        raise ApiError(409, "already_sharing", "You already see this student's summary.")

    # One conditional UPDATE claims the token, so two requests cannot both accept it.
    claimed = db.execute(
        update(Share)
        .where(Share.id == share.id, Share.status == "pending")
        .values(status="active", supporter_id=supporter.id, invite_token_hash=None)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise _not_found()
    db.add(ViewLogEntry(share_id=share.id, event="accepted"))
    if created:
        cookie = create_session(db, supporter)
        set_session_cookie(response, cookie, secure=request.app.state.settings.cookie_secure)
        response.headers["Cache-Control"] = "no-store"
    db.commit()
    return {
        "user": {
            "id": f"u_{supporter.id}",
            "name": supporter.name,
            "initials": initials(supporter.name),
            "role": "supporter",
        },
        "student": {"name": student.name},
    }
