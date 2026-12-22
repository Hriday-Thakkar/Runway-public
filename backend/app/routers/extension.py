"""Pairing the browser extension (docs/api-contract.md section 3.2, "Pair").

- `POST /api/extension/pair-code` (student, cookie and CSRF): a one-time code to type into the
  extension. 8 characters from a 31-letter alphabet with no look-alikes (no 0/O, 1/I/L), shown as
  `ABCD-EFGH`: 31^8 is about 8.5e11 codes (39.6 bits). It lasts 10 minutes, works once, and asking
  for a new one cancels the student's older unused codes. Only its hash is stored.
- `POST /api/extension/pair` (public; the code is the credential): `{ code, deviceName }` returns
  `{ deviceToken }` once. Unknown, expired and used codes give the same 400, and attempts are
  rate limited per address and in total, so codes cannot be probed. Claiming the code is one
  conditional UPDATE, so two requests with one code cannot both pair. Only the token's hash is
  stored. Any `userId` in the body is ignored: the code says whose device it is.
- `GET /api/extension/devices` (student): the paired devices that are not revoked.
- `DELETE /api/extension/devices/{id}` (student, CSRF): revokes the device (`revoked_at`); its
  token stops working at once. 204 every time for one's own device; 404 for anyone else's.
- `GET /api/extension/status` (device token): the device and the sync state the popup shows.

Codes, tokens and their hashes are never logged or returned in errors.
"""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.auth.dependencies import require_device, require_role
from app.auth.ratelimit import Limit
from app.auth.tokens import hash_secret, new_device_token
from app.db import get_db
from app.errors import ApiError
from app.models import Device, PairCode, User, repo
from app.models.types import utcnow

router = APIRouter(prefix="/extension", tags=["extension"])

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
CODE_LIFETIME = timedelta(minutes=10)
DEVICE_NAME_MAX = 100

# Attempts to pair, counted whether they succeed or not.
PAIR_PER_ADDRESS = Limit("pair_address", 20, 15 * 60)
PAIR_OVERALL = Limit("pair_overall", 300, 15 * 60)
CODES_PER_USER = Limit("pair_code_user", 20, 60 * 60)

# `syncs.status` values that mean the job has not finished.
UNFINISHED_SYNC = ("queued", "processing", "running")


def new_pair_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalise_code(code: str) -> str:
    """What the student typed, as stored: upper case, without spaces or dashes."""
    return "".join(ch for ch in code.upper() if ch not in " -\t")


def _shown(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def _device_id(device: Device) -> str:
    return f"dv_{device.id}"


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _zone(user: User | None) -> ZoneInfo:
    try:
        return ZoneInfo(user.timezone) if user else ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


student = require_role("student")


@router.post("/pair-code", status_code=201)
def create_pair_code(
    request: Request, user: User = Depends(student), db: Session = Depends(get_db)
) -> dict:
    request.app.state.rate_limiter.hit(CODES_PER_USER, f"user:{user.id}")
    db.execute(delete(PairCode).where(PairCode.user_id == user.id, PairCode.used_at.is_(None)))
    code = new_pair_code()
    expires_at = utcnow() + CODE_LIFETIME
    db.add(PairCode(code_hash=hash_secret(code), user_id=user.id, expires_at=expires_at))
    db.commit()
    return {
        "code": _shown(code),
        "expiresAt": expires_at.astimezone(_zone(user)).isoformat(),
    }


class PairBody(BaseModel):
    # Unknown fields (for example a `userId`) are ignored: the code decides whose device it is.
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    code: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    device_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=DEVICE_NAME_MAX)
    ] = Field(alias="deviceName")


def _code_did_not_work() -> ApiError:
    return ApiError(
        400,
        "invalid_pair_code",
        "That code didn't work. Get a new code in Runway and try again.",
        fields=["code"],
    )


@router.post("/pair")
def pair(body: PairBody, request: Request, db: Session = Depends(get_db)) -> dict:
    limiter = request.app.state.rate_limiter
    limiter.hit(PAIR_OVERALL, "all")
    limiter.hit(PAIR_PER_ADDRESS, _address(request))

    code = normalise_code(body.code)
    if len(code) != CODE_LENGTH or any(ch not in CODE_ALPHABET for ch in code):
        raise _code_did_not_work()
    code_hash = hash_secret(code)
    now = utcnow()
    user_id = db.scalar(select(PairCode.user_id).where(PairCode.code_hash == code_hash))
    # One conditional UPDATE: of two requests with the same code, only one claims it.
    claimed = db.execute(
        update(PairCode)
        .where(
            PairCode.code_hash == code_hash,
            PairCode.used_at.is_(None),
            PairCode.expires_at > now,
        )
        .values(used_at=now)
    ).rowcount
    if user_id is None or claimed != 1:
        db.rollback()
        raise _code_did_not_work()

    token = new_device_token()
    db.add(Device(user_id=user_id, name=body.device_name, token_hash=hash_secret(token)))
    db.commit()
    return {"deviceToken": token}


@router.get("/devices")
def list_devices(user: User = Depends(student), db: Session = Depends(get_db)) -> dict:
    zone = _zone(user)
    latest = repo.latest_sync(user.id, db)
    return {
        # The Connect screen follows this sync's progress (GET /api/sync/{syncId}) after pairing.
        "latestSyncId": None if latest is None else f"sy_{latest.id}",
        "devices": [
            {
                "id": _device_id(d),
                "name": d.name,
                "lastSeenAt": None
                if d.last_seen_at is None
                else d.last_seen_at.astimezone(zone).isoformat(),
            }
            for d in repo.list_devices(user.id, db)
        ],
    }


@router.delete("/devices/{device_id}", status_code=204)
def revoke_device(
    device_id: str, user: User = Depends(student), db: Session = Depends(get_db)
) -> Response:
    number = device_id.removeprefix("dv_")
    device = (
        repo.get_owned(user.id, db, Device, int(number))
        if number.isdigit() and len(number) < 19
        else None
    )
    if device is None:
        raise ApiError(404, "not_found", "We couldn't find that.")
    if device.revoked_at is None:
        device.revoked_at = utcnow()
        db.commit()
    return Response(status_code=204)


@router.get("/status")
def status(device: Device = Depends(require_device), db: Session = Depends(get_db)) -> dict:
    user = db.get(User, device.user_id)
    sync = repo.latest_sync(device.user_id, db)
    if sync is None:
        sync_json = {"state": "synced", "lastSyncAt": None}
    else:
        sync_json = {
            "state": "syncing" if sync.status in UNFINISHED_SYNC else "synced",
            "lastSyncAt": sync.received_at.astimezone(_zone(user)).isoformat(),
        }
    return {"device": {"id": _device_id(device), "name": device.name}, "sync": sync_json}
