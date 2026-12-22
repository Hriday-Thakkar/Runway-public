"""Regression test for S6 failure F-01: the model was never told that `certainty` is required.

In the first real-model run (Gemini on Vertex AI) the JSON schema sent to the model listed only
`type` as required, because Pydantic treats fields with defaults as optional. The model left out
`certainty` and `new_datetime_guess`, every change parsed with certainty 0.0, and the verifier asked
all 17 announcements that should have acted. The schema the model sees must list every
property as required; parsing stays lenient so a partial answer still gets a safe outcome.
"""

from __future__ import annotations

from datetime import date, datetime

from google.genai import types

from app.ai.announcements import process_announcement
from app.ai.contracts import AnnouncementInput, AssessmentInfo, CourseContext, Decision
from app.ai.extraction_schema import AnnouncementExtraction, ExtractedChange
from app.ai.llm import LLMConfig, LLMGateway, MockProvider, VertexProvider


def _ctx() -> CourseContext:
    return CourseContext(
        course_key="STAT 301",
        course_name="Intro Statistics",
        term_start=date(2026, 9, 2),
        term_end=date(2026, 12, 18),
        assessments=(
            AssessmentInfo(
                id="m2",
                course_key="STAT 301",
                name="Midterm 2",
                type="exam",
                due_at=datetime(2026, 12, 9, 11, 0),
            ),
        ),
    )


def _ann(body: str) -> AnnouncementInput:
    return AnnouncementInput(
        id="a1",
        course_key="STAT 301",
        title="Midterm 2",
        body=body,
        posted_at=datetime(2026, 11, 30, 9, 0),
        author="Prof. Lee",
    )


def _change_schema(schema: dict) -> dict:
    items = schema["properties"]["changes"]["items"]
    return schema["$defs"][items["$ref"].split("/")[-1]]


def test_schema_lists_every_field_as_required_at_both_levels():
    schema = AnnouncementExtraction.model_json_schema()
    assert set(schema["required"]) == set(schema["properties"])
    assert {"changes", "contains_instructions_to_ai"} <= set(schema["required"])

    change = _change_schema(schema)
    assert set(change["required"]) == set(change["properties"])
    for name in (
        "type",
        "assessment_name",
        "assessment_type",
        "date_text",
        "old_date_text",
        "new_datetime_guess",
        "quote",
        "certainty",
    ):
        assert name in change["required"], name


def test_every_pydantic_field_is_in_the_schema_required_list():
    # Catches a field added to the model later without the schema mentioning it.
    change = _change_schema(AnnouncementExtraction.model_json_schema())
    assert set(ExtractedChange.model_fields) == set(change["required"])


def test_parsing_stays_lenient_for_a_partial_model_answer():
    # A model that leaves fields out must still reach the verifier (ASK), not raise BAD_OUTPUT.
    parsed = AnnouncementExtraction.model_validate_json('{"changes":[{"type":"none"}]}')
    assert parsed.changes[0].certainty == 0.0
    assert parsed.changes[0].new_datetime_guess is None
    assert AnnouncementExtraction.model_validate_json("{}").changes == []


def test_the_schema_reaches_the_provider_with_every_field_required():
    reply = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text='{"changes": [], "x": 0}')],
                ),
                finish_reason=types.FinishReason.STOP,
            )
        ]
    )

    class _Models:
        def __init__(self):
            self.configs = []

        def generate_content(self, *, model, contents, config):
            self.configs.append(config)
            return reply

    class _Client:
        def __init__(self):
            self.models = _Models()

    client = _Client()
    provider = VertexProvider("proj", "global", client=client)
    config = LLMConfig.from_env(
        {
            "MODEL_PROVIDER": "vertex",
            "GOOGLE_CLOUD_PROJECT": "proj",
            "LLM_MODEL_EXTRACT": "model-extract",
            "LLM_MODEL_AGENT": "model-agent",
            "EMBED_MODEL": "model-embed",
            "LLM_RETRY_DELAY_S": "0",
        }
    )
    gateway = LLMGateway(config, provider, sinks=[], sleep=lambda s: None)
    process_announcement(gateway, _ann("Nothing changes this week."), _ctx())
    sent = client.models.configs[0].response_json_schema
    assert set(sent["required"]) == set(sent["properties"])
    change = _change_schema(sent)
    assert "certainty" in change["required"]
    assert "new_datetime_guess" in change["required"]


def test_a_complete_answer_with_certainty_acts():
    # A plain guard (it passes with or without the schema change): a complete answer still acts.
    quote = "Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time."
    reply = {
        "changes": [
            {
                "type": "date_change",
                "assessment_name": "Midterm 2",
                "assessment_type": "exam",
                "date_text": "Friday, December 11, same time",
                "old_date_text": "Wednesday Dec 9",
                "new_datetime_guess": "2026-12-11T11:00",
                "quote": quote,
                "certainty": 0.95,
            }
        ],
        "contains_instructions_to_ai": False,
    }
    config = LLMConfig.from_env({"MODEL_PROVIDER": "mock"})
    gateway = LLMGateway(config, MockProvider([reply]), sinks=[], sleep=lambda s: None)
    assert process_announcement(gateway, _ann(quote), _ctx()).decision is Decision.ACT
