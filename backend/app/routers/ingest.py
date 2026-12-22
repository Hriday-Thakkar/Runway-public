"""`POST /api/ingest/sync`: the extension's Canvas payload (C3, contract 3.2).

Only a paired device's bearer token reaches this route (`require_device`); the student is the
token's owner, never anything in the body. The body is read with a size cap, validated with
`SyncPayload`, stored in one transaction (`app/ingest/store.py`), then `process_sync` is queued
after the commit. Nothing here calls a model, and neither the body nor the token is ever logged.

`GET /api/sync/{syncId}` (B4): the progress the Connect screen polls; see `sync_progress`.

`POST /api/ingest/files` (A6): the bytes of one syllabus file the extension downloaded from the
student's own Canvas session, sent after the sync so a large PDF never holds it up. The body is the
file, the query says which (`courseId` is Canvas's id, `fileId`, `name`); the text is extracted
here (`app.ingest.filetext`) and only the text is kept. 202 `{ "status": "queued" | "saved" |
"unchanged", "fileStatus": "ok" | "unsupported" | "blocked" | "error" }`; 400 for a file over 10 MB;
401 without a device token; 404 for a course that is not this student's; 409 when the class
already holds six downloaded files.

With `purpose=course` the file is one of the class's other files, sent only when the student
allowed course files in Settings (`users.canvas_files`): its text goes in `course_files.text`
(revision sets read it) and the syllabus is not read again. 409 `files_not_allowed` when the
student did not allow it, 400 for a file over their size limit, 404 for a file the last sync did
not list.

`GET /api/ingest/file-settings` (device token): `{ "canvasFiles": "syllabus" | "course_files",
"maxFileBytes" }`, so the extension knows what it may download before it downloads anything.

Responses: 202 `{ "syncId": "sy_12", "status": "queued" }`; 400 `validation_failed` with
`error.fields` (camelCase paths) for a bad, oversized or inconsistent body, with no rows written;
401 `not_signed_in` without a valid device token. If queueing fails after the commit, the data
stays, the sync is marked `failed` with a log line, and the answer is 202 with `"status": "failed"`.
"""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.dependencies import require_device, require_role
from app.db import get_db
from app.errors import ApiError
from app.ingest.files import TooManyFiles, store_file_text
from app.ingest.filetext import MAX_FILE_BYTES, STATUS_OK, extract_file_text
from app.ingest.schemas import InconsistentPayload, SyncPayload
from app.ingest.store import STATUS_DONE, STATUS_FAILED, ingest
from app.models import Course, CourseFile, Device, Sync, User, repo
from app.models.types import utcnow
from app.workers.queue import enqueue

log = logging.getLogger(__name__)
router = APIRouter()

# Bytes. The schema's own limits are far below this; the cap stops a huge body before parsing.
MAX_BODY_BYTES = 20 * 1024 * 1024


def _invalid(fields: list[str]) -> ApiError:
    return ApiError(400, "validation_failed", "That sync wasn't valid.", fields=fields)


async def _read_body(request: Request, limit: int | None = None) -> bytes:
    limit = MAX_BODY_BYTES if limit is None else limit  # read at call time (tests lower it)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise _invalid(["body"])
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise _invalid(["body"])
        chunks.append(chunk)
    return b"".join(chunks)


def _fields(error: ValidationError) -> list[str]:
    """Field paths only: values may be private text."""
    fields: set[str] = set()
    for item in error.errors():
        cause = (item.get("ctx") or {}).get("error")
        if isinstance(cause, InconsistentPayload):
            fields.update(cause.fields)
        elif item["type"] == "json_invalid":
            fields.add("body")
        else:
            fields.add(".".join(str(part) for part in item["loc"]) or "body")
    return sorted(fields)


def _validate(body: bytes) -> SyncPayload:
    try:
        return SyncPayload.model_validate_json(body)
    except ValidationError as error:
        raise _invalid(_fields(error)) from None


@router.post("/ingest/sync", status_code=202)
async def ingest_sync(
    request: Request,
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
) -> JSONResponse:
    payload = _validate(await _read_body(request))
    user_id = device.user_id
    for attempt in (1, 2):
        try:
            result = ingest(user_id, device.id, db, payload)
            db.commit()
            break
        except IntegrityError:
            # Two syncs of one student raced on a unique key; the second try sees the first's rows.
            db.rollback()
            if attempt == 2:
                raise
    sync = result.sync
    sync_id = sync.id

    status = sync.status
    try:
        enqueue("process_sync", sync_id)
    except Exception as exc:  # noqa: BLE001 - the data is stored; report the failure in the sync
        log.error("ingest: could not queue sync %s (%s)", sync_id, type(exc).__name__)
        db.rollback()
        db.refresh(sync)
        sync.status = STATUS_FAILED
        sync.log = [
            *(sync.log or []),
            {"text": "Could not start reading your changes", "done": False},
        ]
        db.commit()
        status = STATUS_FAILED
    return JSONResponse({"syncId": f"sy_{sync_id}", "status": status}, status_code=202)


# ----- B4: GET /api/sync/{syncId} --------------------------------------------------------------
# The Connect screen's first-sync log has about seven lines (design/INTERACTIONS.md, 01 Connect):
# ingest writes four, process_sync appends the rest. Progress is the share of that many lines done,
# held below 1 until the sync has finished, so the bar never goes back and never ends early.
EXPECTED_LINES = 7
MAX_LINES = 50
MAX_LINE_TEXT = 300
HEADLINE_RUNNING = "Reading your classes…"
HEADLINE_DONE = "All set. Your plan is ready."
HEADLINE_FAILED = "Something went wrong while reading your classes. It will retry."


def _sync_number(sync_id: str) -> int | None:
    number = sync_id.removeprefix("sy_")
    if number == sync_id or not number.isdigit() or len(number) > 18:
        return None
    return int(number)


def _lines(log_value: object) -> list[dict]:
    """The stored log as `{text, done}` lines. Anything else in it is skipped, never an error."""
    if not isinstance(log_value, list):
        return []
    lines = []
    for item in log_value[:MAX_LINES]:
        if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"].strip():
            lines.append({"text": item["text"][:MAX_LINE_TEXT], "done": item.get("done") is True})
    return lines


def sync_progress(sync: Sync) -> dict:
    """`{done, failed, progress, headline, lines}`. `done` is true once the job has stopped,
    whether it finished or failed, so the Connect screen never waits forever; `failed` says which.
    The lines are our own words (store.py and the pipeline write them), returned as plain text."""
    lines = _lines(sync.log)
    finished = sync.status == STATUS_DONE
    failed = sync.status == STATUS_FAILED
    if finished:
        progress = 1.0
    else:
        done_lines = sum(1 for line in lines if line["done"])
        progress = round(min(done_lines / max(EXPECTED_LINES, len(lines)), 0.95), 2)
    headline = HEADLINE_DONE if finished else HEADLINE_FAILED if failed else HEADLINE_RUNNING
    return {
        "done": finished or failed,
        "failed": failed,
        "progress": progress,
        "headline": headline,
        "lines": lines,
    }


student = require_role("student")


@router.get("/sync/{sync_id}")
def get_sync_progress(
    sync_id: str,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> JSONResponse:
    number = _sync_number(sync_id)
    sync = repo.get_owned(user.id, db, Sync, number) if number is not None else None
    if sync is None:
        raise ApiError(404, "not_found", "We couldn't find that.")
    return JSONResponse(sync_progress(sync), headers={"Cache-Control": "no-store"})


@router.post("/ingest/files", status_code=202)
async def ingest_file(
    request: Request,
    course_id: int = Query(alias="courseId", ge=1),
    file_id: int = Query(alias="fileId", ge=1),
    name: str = Query(default="", max_length=300),
    purpose: Literal["syllabus", "course"] = Query(default="syllabus"),
    device: Device = Depends(require_device),
    db: Session = Depends(get_db),
) -> dict:
    """Keep the text of one syllabus file and have the class's syllabus read again, or keep the
    text of one course file the student allowed Runway to read."""
    user_id = device.user_id
    owner = db.get(User, user_id)
    limit = MAX_FILE_BYTES
    if purpose == "course":
        if owner is None or owner.canvas_files != "course_files":
            raise ApiError(
                409, "files_not_allowed", "Course files are turned off in Runway's settings."
            )
        limit = min(MAX_FILE_BYTES, owner.max_file_mb * 1024 * 1024)
    data = await _read_body(request, limit)
    course = db.scalar(
        select(Course).where(Course.user_id == user_id, Course.canvas_course_id == course_id)
    )
    if course is None:
        raise ApiError(404, "not_found", "We couldn't find that class.")
    listed = None
    if purpose == "course":
        listed = db.scalar(
            select(CourseFile).where(
                CourseFile.user_id == user_id,
                CourseFile.course_id == course.id,
                CourseFile.canvas_id == file_id,
            )
        )
        if listed is None:
            raise ApiError(404, "not_found", "We couldn't find that file.")
    result = await run_in_threadpool(
        extract_file_text, name, request.headers.get("content-type"), data
    )
    if listed is not None:
        text = result.text if result.status == STATUS_OK else None
        changed = listed.text != text
        listed.text = text
        db.commit()
        return {"status": "saved" if changed else "unchanged", "fileStatus": result.status}
    try:
        stored = store_file_text(user_id, db, course, file_id, name, result, utcnow())
    except TooManyFiles:
        raise ApiError(
            409, "too_many_files", "That class already has its syllabus files."
        ) from None
    local_id = course.id
    db.commit()
    if not stored.changed:
        return {"status": "unchanged", "fileStatus": stored.status}
    try:
        enqueue("read_syllabus", user_id, local_id)
    except Exception as exc:  # noqa: BLE001 - the text is kept; the next sync reads it
        log.error("ingest: could not queue the syllabus read (%s)", type(exc).__name__)
        return {"status": "saved", "fileStatus": stored.status}
    return {"status": "queued", "fileStatus": stored.status}


@router.get("/ingest/file-settings")
def file_settings(device: Device = Depends(require_device), db: Session = Depends(get_db)) -> dict:
    """Which Canvas files the student lets the extension download, and how large."""
    owner = db.get(User, device.user_id)
    allowed = owner is not None and owner.canvas_files == "course_files"
    size = min(MAX_FILE_BYTES, (owner.max_file_mb if owner else 10) * 1024 * 1024)
    return {"canvasFiles": "course_files" if allowed else "syllabus", "maxFileBytes": size}
