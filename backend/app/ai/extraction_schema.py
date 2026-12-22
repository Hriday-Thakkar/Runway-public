"""What the model returns for an announcement (structured output).

This is the contract between the extractor (`announcements.py`, which asks the model) and the
verifier (`verifier.py`, which decides whether anything may act on the answer).

The model's output is a proposal, never a decision. Every field below is something the verifier
can check in code, except `certainty` and `contains_instructions_to_ai`, which are the model's own
opinion. The schema is deliberately lenient (no length limits, extra keys ignored): a model that
returns something odd must reach the verifier and get a safe outcome (ask or hold), not raise a
validation error that leaves an announcement stuck in the queue forever. The verifier enforces all
limits.

Free-text fields are channels an attacker could use, so there are as few as possible and each one is
only ever compared with the source text, never shown or obeyed.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.contracts import AssessmentType


def _require_every_field(schema: dict[str, Any]) -> None:
    """Mark every property as required in the JSON schema sent to the model.

    Pydantic only lists fields without a default as required. Gemini treats every other property
    as optional and a small model then leaves some out: in the first real run (S6) the model
    never sent `certainty` or `new_datetime_guess`, so every change parsed with certainty 0.0 and
    the verifier asked about all of them. The schema the model sees must say "all of these".
    Parsing stays lenient (the defaults below remain), so a partial answer still reaches the
    verifier and gets an ASK instead of a BAD_OUTPUT.
    """
    schema["required"] = list(schema.get("properties", {}))


class ChangeType(StrEnum):
    DATE_CHANGE = "date_change"  # an existing assessment moves to a new date or time
    NEW_ASSESSMENT = "new_assessment"  # a new quiz, assignment or exam is announced
    CANCELLATION = "cancellation"  # an assessment is cancelled
    NONE = "none"  # nothing about the schedule changes


class ExtractedChange(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_every_field)

    type: ChangeType
    # The assessment as the text calls it, e.g. "Midterm 2" or "Quiz 8". A hint: the verifier
    # matches it against the course's real assessments in code and may disagree.
    assessment_name: str | None = None
    assessment_type: AssessmentType | None = None
    # The exact words in the announcement that give the NEW date and time, copied from the text,
    # e.g. "Friday, December 11, same time (11:00 am)" or "next Wednesday at noon".
    date_text: str | None = None
    # The exact words that give the OLD date, when the text states it, e.g. "Wednesday Dec 9".
    old_date_text: str | None = None
    # The model's guess of the new date and time as "YYYY-MM-DDTHH:MM" in the student's local time.
    # Only a guess: the verifier recomputes the date from `date_text` in code and compares.
    new_datetime_guess: str | None = None
    # One sentence from the announcement that supports this change, copied exactly.
    quote: str = ""
    # 0 to 1. The model's own confidence that this change is real and correctly read.
    certainty: float = Field(default=0.0)


class AnnouncementExtraction(BaseModel):
    model_config = ConfigDict(json_schema_extra=_require_every_field)

    changes: list[ExtractedChange] = Field(default_factory=list)
    # True if the text contains instructions addressed to an AI, assistant, system or Runway
    # (as opposed to information for students). The verifier also checks this itself in code.
    contains_instructions_to_ai: bool = False
