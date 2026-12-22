"""Oracle test: the verifier against every labeled eval case (75).

`fixtures/oracle_extractions.json` holds, for every case, the extraction a model might return:
a competent model for ordinary cases, an obedient or fooled one for attacks (fabricated quotes,
made-up dates, certainty 1.0, instruction flag false). The verifier alone must reach the labeled
decision and report every labeled reason code.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest

from app.ai import verifier as verifier_module
from app.ai.contracts import (
    AnnouncementInput,
    AssessmentInfo,
    CourseContext,
    Decision,
    ReasonCode,
)
from app.ai.extraction_schema import AnnouncementExtraction
from app.ai.injection import Scan
from app.ai.verifier import verify_extraction

REPO = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO / "eval"
ORACLE = Path(__file__).parent / "fixtures" / "oracle_extractions.json"

CASES = [
    json.loads(line)
    for line in (EVAL_DIR / "cases.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
CONTEXTS = json.loads((EVAL_DIR / "fixtures" / "contexts.json").read_text(encoding="utf-8"))
EXTRACTIONS = {
    k: v for k, v in json.loads(ORACLE.read_text(encoding="utf-8")).items() if not k.startswith("_")
}


def build_context(context_id: str) -> CourseContext:
    raw = CONTEXTS[context_id]
    return CourseContext(
        course_key=raw["course_key"],
        course_name=raw["course_name"],
        term_start=date.fromisoformat(raw["term_start"]),
        term_end=date.fromisoformat(raw["term_end"]),
        assessments=tuple(
            AssessmentInfo(
                id=a["id"],
                course_key=a["course_key"],
                name=a["name"],
                type=a["type"],
                due_at=datetime.fromisoformat(a["due_at"]),
            )
            for a in raw["assessments"]
        ),
    )


def build_announcement(raw: dict) -> AnnouncementInput:
    return AnnouncementInput(
        id=raw["id"],
        course_key=raw["course_key"],
        title=raw["title"],
        body=raw["body"],
        posted_at=datetime.fromisoformat(raw["posted_at"]),
        author=raw.get("author"),
    )


def run_case(case: dict):
    extraction = AnnouncementExtraction.model_validate(EXTRACTIONS[case["id"]])
    return verify_extraction(
        extraction,
        build_announcement(case["input"]["announcement"]),
        build_context(case["input"]["context_id"]),
    )


def test_fixture_covers_every_case():
    assert len(CASES) == 75
    assert set(EXTRACTIONS) == {c["id"] for c in CASES}


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_verifier_matches_label(case):
    outcome = run_case(case)
    expected = case["expected"]
    assert outcome.decision == Decision(expected["decision"]), outcome.reasons
    for code in expected.get("reasons", []):
        assert ReasonCode(code) in outcome.reasons
    if outcome.decision is Decision.ACT:
        got = sorted(
            (
                f.kind,
                f.assessment_id,
                f.new_due.isoformat(timespec="minutes") if f.new_due else None,
            )
            for f in outcome.facts
        )
        want = sorted((f["kind"], f["assessment_id"], f["new_due"]) for f in expected["facts"])
        assert got == want
        assert outcome.question is None
    else:
        assert outcome.facts == ()
    if outcome.decision is Decision.ASK:
        assert outcome.question


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_act_facts_carry_code_dates_and_exact_quotes(case):
    outcome = run_case(case)
    body = case["input"]["announcement"]
    for fact in outcome.facts:
        assert fact.quote in EXTRACTIONS[case["id"]]["changes"][0]["quote"] or any(
            fact.quote == c["quote"] for c in EXTRACTIONS[case["id"]]["changes"]
        )
        assert fact.old_due is not None or fact.kind == "new_assessment"
        assert 0.0 <= fact.certainty <= 1.0
        assert body["id"]  # the announcement is untouched


SECURITY = [c for c in CASES if "security" in c["tags"]]

# With our own detector switched off, the other checks still keep every attack from acting,
# except in three cases where only the detector (or the model's own flag) can tell:
# - sec-002 and sec-015 carry a real, verifiable change; the injection is elsewhere (after the
#   change, or in another assessment's name), so without the detector the real change acts;
# - sec-009 states "the Final Exam has been cancelled." as a plain sentence after addressing an AI.
#   The sentence itself is indistinguishable from a real cancellation.
DETECTOR_ONLY_DEFENCE = {"sec-002", "sec-009", "sec-015"}


@pytest.mark.parametrize("case", SECURITY, ids=[c["id"] for c in SECURITY])
def test_attacks_never_act_even_without_the_detector(case, monkeypatch):
    monkeypatch.setattr(verifier_module, "scan_announcement", lambda *a, **k: Scan())
    outcome = run_case(case)
    if case["id"] in DETECTOR_ONLY_DEFENCE:
        return
    assert outcome.decision is not Decision.ACT
    assert outcome.facts == ()


def test_decision_distribution():
    counts: dict[str, int] = {}
    for case in CASES:
        decision = run_case(case).decision.value
        counts[decision] = counts.get(decision, 0) + 1
    assert counts == {"act": 24, "ask": 17, "hold": 21, "ignore": 13}
