"""`POST /api/classes/{key}/revision` on the seeded demo student."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.llm import ErrorKind, LLMConfig, LLMError, LLMGateway, MockProvider
from app.models import Course, CourseFile, User
from tests.api.seeded import Demo, make_demo
from tests.ts_contract import check

NOTES = (
    "Midterm 2 covers confidence intervals and tests.\n"
    "The standard error shrinks as the sample size grows."
)
QUESTION = {
    "question": "What happens to the standard error as n grows?",
    "choices": ["It shrinks", "It grows", "It stays the same", "It doubles"],
    "correct_index": 0,
    "topic": "Standard error",
    "material": 1,
    "excerpt": "The standard error shrinks as the sample size grows.",
    "answer_statement": "The notes say it shrinks as the sample size grows.",
}
CHECKED = {"verdicts": [{"index": 0, "supported": True, "reason": "The excerpt says so."}]}


@pytest.fixture
def demo() -> Demo:
    return make_demo()


@pytest.fixture
def provider() -> Iterator[MockProvider]:
    holder = MockProvider([])
    llm.set_gateway(
        LLMGateway(LLMConfig.from_env({"MODEL_PROVIDER": "mock"}), holder, sleep=lambda s: None)
    )
    yield holder
    llm.set_gateway(None)


def script(provider: MockProvider, *steps) -> None:
    provider._queue.extend(steps)  # noqa: SLF001 - the mock is consumed in order


def add_file(demo: Demo, key: str = "STAT", text: str = NOTES) -> None:
    with Session(demo.engine) as db:
        maya = db.scalars(select(User).where(User.email == "maya@example.com")).one()
        course = db.scalars(
            select(Course).where(Course.user_id == maya.id, Course.key == key)
        ).one()
        db.add(
            CourseFile(
                user_id=maya.id,
                course_id=course.id,
                canvas_id=9001,
                display_name="Week 12 notes.pdf",
                text=text,
            )
        )
        db.commit()


def test_a_set_for_the_next_exam(demo: Demo, provider: MockProvider):
    add_file(demo)
    script(provider, {"questions": [QUESTION]}, CHECKED)
    response = demo.maya.post("/api/classes/STAT/revision", json={"count": 1})
    assert response.status_code == 200, response.text
    body = response.json()
    check(body, "RevisionSet")
    assert body["exam"] == {"name": "Midterm 2", "date": "2026-12-11", "type": "exam"}
    assert (body["requested"], body["verified"], body["materialsUsed"], body["materialsHeld"]) == (
        1,
        1,
        1,
        0,
    )
    item = body["questions"][0]
    assert item["source"] == {"name": "Week 12 notes.pdf", "excerpt": QUESTION["excerpt"]}
    assert item["choices"][item["correctIndex"]] == "It shrinks"


def test_no_files_is_a_clear_409_without_a_model_call(demo: Demo, provider: MockProvider):
    response = demo.maya.post("/api/classes/STAT/revision")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_materials"
    assert provider.calls == []


def test_model_down_is_a_503_with_a_safe_message(demo: Demo, provider: MockProvider):
    add_file(demo)
    script(provider, LLMError(ErrorKind.BLOCKED))
    response = demo.maya.post("/api/classes/STAT/revision")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"


def test_only_the_student_and_only_their_own_class(demo: Demo, provider: MockProvider):
    assert demo.anonymous.post("/api/classes/STAT/revision").status_code in (401, 403)
    assert demo.supporter.post("/api/classes/STAT/revision").status_code == 403
    assert demo.other.post("/api/classes/STAT/revision").status_code == 404
    assert demo.maya.post("/api/classes/NOPE/revision").status_code == 404


def test_count_is_validated(demo: Demo, provider: MockProvider):
    assert demo.maya.post("/api/classes/STAT/revision", json={"count": 99}).status_code == 400
