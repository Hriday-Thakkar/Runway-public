"""`POST /api/classes/{key}/revision`: a revision set for the class's next exam or quiz.

The set is made on request from the class's Canvas files and course pages (`app.revision.sets`)
and is not stored. Only the signed-in student's own rows are read; another student's class key
looks like a missing one (404).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.llm import LLMError, get_gateway
from app.auth.dependencies import require_role
from app.builders.student import load_student
from app.db import get_db
from app.errors import ApiError
from app.models import User, repo
from app.models.courses import CourseDocument
from app.revision.sets import (
    DEFAULT_COUNT,
    MAX_COUNT,
    Material,
    RevisionError,
    make_set,
    next_exam,
)

router = APIRouter(tags=["revision"])

Student = Annotated[User, Depends(require_role("student"))]
Db = Annotated[Session, Depends(get_db)]


class RevisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    count: Annotated[int, Field(ge=1, le=MAX_COUNT)] = DEFAULT_COUNT


@router.post("/classes/{key}/revision")
def post_revision(
    key: str, request: Request, user: Student, db: Db, body: RevisionBody | None = None
) -> dict:
    data = load_student(user, db, request.app.state.settings.today)
    cd = data.course(key)
    if cd is None:
        raise ApiError(404, "not_found", "We couldn't find that.")
    course = cd.course
    exam = next_exam(
        [
            (a.name, a.type, data.local(a.due_at).date() if a.due_at else None)
            for a in cd.assessments
        ],
        data.today,
    )
    files = [
        Material(f.display_name, f.text or "")
        for f in repo.list_course_files(user.id, db, course.id)
    ]
    pages = db.scalars(
        select(CourseDocument)
        .where(CourseDocument.user_id == user.id, CourseDocument.course_id == course.id)
        .order_by(CourseDocument.id)
    )
    materials = files + [Material(p.title, p.text or "") for p in pages]
    try:
        result = make_set(
            get_gateway(),
            exam,
            materials,
            (body or RevisionBody()).count,
            course=f"{course.code} {course.name}",
        )
    except RevisionError as exc:
        raise ApiError(409, exc.code, exc.message) from None
    except LLMError as exc:
        raise ApiError(503, "model_unavailable", exc.user_message) from None
    return {
        "classKey": course.key,
        "exam": {
            "name": result.exam.name,
            "date": result.exam.due.isoformat(),
            "type": result.exam.kind,
        },
        "questions": result.questions,
        "requested": result.requested,
        "verified": len(result.questions),
        "materialsUsed": result.materials_used,
        "materialsHeld": result.materials_held,
    }
