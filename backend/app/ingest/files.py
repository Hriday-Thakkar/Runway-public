"""Storing the text of a downloaded course file as a course document (A6).

The text becomes a `CourseDocument` with `source = "file_download"`, which the syllabus step reads
like any other syllabus text (`app.pipeline.syllabus_step`). The bytes are never kept: only the
extracted text, the file's name and a hash of the text. A file that cannot be read (a scan, a
password-protected PDF, a type Runway does not open) is kept as a row with its status and no text,
so the class page can say so and offer the paste box instead of leaving the student guessing.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.ingest.filetext import STATUS_OK, FileText
from app.models import Course, CourseDocument, repo

SOURCE = "file_download"
MAX_FILES_PER_COURSE = 6  # a class has one syllabus; the rest of the room is for a retry
MAX_TITLE_CHARS = 200


@dataclass(frozen=True)
class StoredFile:
    changed: bool  # False when the same text was already stored: nothing to read again
    status: str


class TooManyFiles(Exception):
    """The class already holds `MAX_FILES_PER_COURSE` downloaded files."""


def clean_title(name: str) -> str:
    printable = "".join(ch for ch in name if ch.isprintable()).strip()
    return printable[:MAX_TITLE_CHARS] or "Syllabus file"


def store_file_text(
    user_id: int,
    db: Session,
    course: Course,
    file_id: int,
    name: str,
    result: FileText,
    now: datetime,
) -> StoredFile:
    """Keep the file's text (or its status) as this class's document `file:<id>`."""
    key = f"file:{file_id}"
    docs = repo.list_course_documents(user_id, db, course.id)
    row = next((d for d in docs if d.canvas_key == key), None)
    if row is None:
        if sum(1 for d in docs if d.source == SOURCE) >= MAX_FILES_PER_COURSE:
            raise TooManyFiles
        row = CourseDocument(user_id=user_id, course_id=course.id, canvas_key=key, title="")
        db.add(row)
        was = (None, None)
    else:
        was = (row.status, row.content_hash)
    digest = None
    if result.status == STATUS_OK and result.text is not None:
        digest = hashlib.sha256(result.text.encode("utf-8")).hexdigest()
    row.title = clean_title(name)
    row.purpose = "syllabus"
    row.source = SOURCE
    row.status = result.status
    row.text = result.text if result.status == STATUS_OK else None
    row.content_hash = digest
    row.fetched_at = now
    return StoredFile(changed=was != (result.status, digest), status=result.status)
