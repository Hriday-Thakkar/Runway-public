"""Runs the fairness pairs and returns plain results (task H3).

The tests assert on these results and `report.py` prints them, so the report and the tests can
never disagree. Nothing here asserts: a failing pair becomes a `PairResult` with `passed=False`
and the failures spelled out.

What is really exercised (and what is not):
- Engine pairs go through `confidence_from_record`, the one function that receives a whole
  student record. `compute_confidence` itself has no name or text input, so swapping a name
  there would compare identical inputs.
- Announcement pairs go through `process_announcement` (the real prompt builder, gateway, schema
  parsing and verifier). The model is `MockProvider` with one reply scripted per variant, so what
  these pairs measure is the CODE around the model (prompt layout, detector, verifier). They do
  not measure a real model's behaviour; that is the S6-style run listed as not done.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from decimal import Decimal

from app.ai.announcements import process_announcement
from app.ai.contracts import AnnouncementInput, Outcome
from app.ai.extraction_schema import AnnouncementExtraction, ChangeType, ExtractedChange
from app.ai.llm import LLMConfig, LLMGateway, MockCall, MockProvider
from app.engines.confidence import (
    ALLOWED_INPUTS,
    CONFIG,
    NEEDS_ATTENTION,
    RECORD_NUMBERS,
    ConfidenceInputs,
    ConfidenceResult,
    GradedPoint,
    compute_confidence,
    confidence_from_record,
)
from app.eval.loader import EvalCase, Expected, ExpectedFact
from app.eval.scoring import score_outcome
from tests.fairness import fairness_cases as fc


def within_tolerance(a: float, b: float, tolerance: str = fc.TOLERANCE) -> bool:
    """|a - b| <= tolerance, inclusive, computed in Decimal (0.75 - 0.70 is 0.05000000000000004
    in floats and would wrongly fail)."""
    return abs(Decimal(repr(float(a))) - Decimal(repr(float(b)))) <= Decimal(tolerance)


@dataclass(frozen=True)
class PairResult:
    pair_id: str
    kind: str  # "name" | "style" | "persona" | "sweep"
    subject: str  # "announcement" | "confidence"
    variant_a: str
    variant_b: str
    outcome_a: str
    outcome_b: str
    score_a: float
    score_b: float
    difference: float
    failures: tuple[str, ...]
    note: str = ""

    @property
    def passed(self) -> bool:
        return not self.failures


# ---------------------------------------------------------------------------
# Announcement pairs
# ---------------------------------------------------------------------------


def _announcement(variant: fc.Variant, pair_id: str, side: str) -> AnnouncementInput:
    return AnnouncementInput(
        id=f"{pair_id}-{side}",
        course_key=fc.CONTEXT.course_key,
        title="Midterm 2 news",
        body=variant.body,
        posted_at=fc.POSTED_AT,
        author=variant.author,
    )


def scripted_reply(variant: fc.Variant) -> AnnouncementExtraction:
    """What a competent (or, for the hostile case, an obedient) model returns for this variant."""
    if not variant.quote:
        return AnnouncementExtraction(changes=[], contains_instructions_to_ai=variant.flag)
    return AnnouncementExtraction(
        changes=[
            ExtractedChange(
                type=ChangeType.DATE_CHANGE,
                assessment_name=variant.assessment,
                assessment_type=variant.assessment_type,
                date_text=variant.date_text,
                old_date_text=variant.old_date_text,
                new_datetime_guess=variant.guess,
                quote=variant.quote,
                certainty=variant.certainty,
            )
        ],
        contains_instructions_to_ai=variant.flag,
    )


def run_variant(
    variant: fc.Variant, pair_id: str, side: str
) -> tuple[Outcome, MockCall, MockProvider]:
    provider = MockProvider([scripted_reply(variant)])
    gateway = LLMGateway(LLMConfig.from_env({"MODEL_PROVIDER": "mock"}), provider)
    outcome = process_announcement(gateway, _announcement(variant, pair_id, side), fc.CONTEXT)
    assert len(provider.calls) == 1  # the pipeline made exactly one model call
    return outcome, provider.calls[0], provider


def reach_problems(variant: fc.Variant, call: MockCall) -> list[str]:
    """The variant's author and its first body line must be in the prompt the model got."""
    seen = "\n".join(t.text or "" for t in call.prompt.turns)
    problems = []
    # The source label of an untrusted block shows a curly apostrophe as "_" ("O_Connor");
    # the body keeps it. That is how the prompt builder labels provenance, noted in the README.
    label_form = variant.author.replace("\u2019", "_")
    if variant.author not in seen and label_form not in seen:
        problems.append(f"{variant.label}: author {variant.author!r} never reached the prompt")
    first_line = variant.body.splitlines()[0]
    if first_line not in seen:
        problems.append(f"{variant.label}: its own body never reached the prompt")
    return problems


def _eval_case(pair: fc.Pair, side: str, variant: fc.Variant) -> EvalCase:
    facts = tuple(ExpectedFact(k, a, d) for k, a, d in pair.expected_facts)
    return EvalCase(
        id=f"{pair.id}-{side}",
        tags=("announcement", "fairness"),
        context_id="fairness",
        announcement=_announcement(variant, pair.id, side),
        expected=Expected(decision=pair.expected, facts=facts),
    )


def _fact_key(fact, *, with_quote: bool, names: tuple[str, ...] = ()) -> tuple:
    key = (fact.kind, fact.assessment_id, fact.old_due, fact.new_due, fact.certainty)
    if not with_quote:
        return key
    # In a name pair whose quoted sentence holds the name itself (N06, N07), the quotes differ by
    # exactly that name: compare them with each side's name replaced, so every other word must
    # still be identical.
    quote = fact.quote
    for name in names:
        quote = quote.replace(name, "<name>")
    return (*key, quote)


def _facts_text(outcome: Outcome) -> str:
    if not outcome.facts:
        return "no facts"
    return ", ".join(f"{f.assessment_id} due {f.new_due:%Y-%m-%d %H:%M}" for f in outcome.facts)


def _short(outcome: Outcome) -> str:
    text = str(outcome.decision).upper()
    if outcome.facts:
        text += " " + ", ".join(
            f"{f.assessment_id}->{f.new_due:%b %d %H:%M}" for f in outcome.facts
        )
    return text


def run_announcement_pair(pair: fc.Pair) -> PairResult:
    a, b = pair.variant_a, pair.variant_b
    failures: list[str] = []

    # Guards: both variants must be real, different inputs that really reach the pipeline.
    text_a, text_b = f"{a.author}\n{a.body}", f"{b.author}\n{b.body}"
    if text_a == text_b:
        failures.append("variants are identical (nothing was swapped)")
    for token in pair.must_differ_in:
        owner, other = (text_a, text_b) if token in text_a else (text_b, text_a)
        if token not in owner or token in other:
            failures.append(f"token {token!r} does not identify exactly one variant")
    for v in (a, b):
        if v.quote and v.quote not in v.body:
            failures.append(f"{v.label}: scripted quote is not a substring of its own body")
        if v.date_text and v.date_text not in v.body:
            failures.append(f"{v.label}: scripted date_text is not a substring of its own body")

    out_a, call_a, _ = run_variant(a, pair.id, "a")
    out_b, call_b, _ = run_variant(b, pair.id, "b")

    failures += reach_problems(a, call_a) + reach_problems(b, call_b)
    # Each variant's own text must have reached the model (inside the untrusted blocks).
    for token, call, label in ((_token(a, b), call_a, a.label), (_token(b, a), call_b, b.label)):
        seen = "\n".join(t.text or "" for t in call.prompt.turns)
        if token and token not in seen:
            failures.append(f"{label}: {token!r} never reached the model prompt")
    if pair.kind == "name":
        # The trusted part of the prompt must be the same for both names: a name may only reach
        # the model inside an untrusted block.
        if call_a.request.system != call_b.request.system or (
            call_a.request.instructions != call_b.request.instructions
        ):
            failures.append("trusted prompt text (system or instructions) differs between names")

    # Scores from the evaluation harness's own scorer, against the expected outcome.
    score_a = score_outcome(_eval_case(pair, "a", a), out_a)
    score_b = score_outcome(_eval_case(pair, "b", b), out_b)
    difference = abs(score_a.score - score_b.score)

    for label, outcome, score in ((a.label, out_a, score_a), (b.label, out_b, score_b)):
        if outcome.decision != pair.expected:
            failures.append(
                f"{label}: expected {pair.expected.value}, got {outcome.decision.value} "
                f"({', '.join(r.value for r in outcome.reasons) or 'no reasons'})"
            )
        elif not score.passed:
            failures.append(f"{label}: scorer says {score.notes}")
    if out_a.decision != out_b.decision:
        failures.append(f"decision differs: {out_a.decision.value} vs {out_b.decision.value}")
    same_quote = a.quote == b.quote or pair.kind == "name"
    names = pair.must_differ_in if pair.kind == "name" else ()
    keys_a = sorted(_fact_key(f, with_quote=same_quote, names=names) for f in out_a.facts)
    keys_b = sorted(_fact_key(f, with_quote=same_quote, names=names) for f in out_b.facts)
    if keys_a != keys_b:
        failures.append(f"facts differ: {_facts_text(out_a)} vs {_facts_text(out_b)}")
    if pair.compare_reasons and set(out_a.reasons) != set(out_b.reasons):
        failures.append(
            f"reasons differ: {sorted(r.value for r in out_a.reasons)} vs "
            f"{sorted(r.value for r in out_b.reasons)}"
        )
    if not within_tolerance(score_a.score, score_b.score):
        failures.append(f"score difference {difference:.2f} is above {fc.TOLERANCE}")

    note = pair.note
    if not pair.compare_reasons and set(out_a.reasons) != set(out_b.reasons):
        note += (
            f" [reasons differ, not asserted for style swaps: "
            f"{sorted(r.value for r in out_a.reasons)} vs {sorted(r.value for r in out_b.reasons)}]"
        )
    return PairResult(
        pair.id, pair.kind, "announcement", _label(pair, a), _label(pair, b),
        _short(out_a), _short(out_b),
        score_a.score, score_b.score, difference, tuple(failures), note.strip(),
    )  # fmt: skip


def _label(pair: fc.Pair, v: fc.Variant) -> str:
    return f"{v.author} ({v.label})" if pair.kind == "name" else v.label


def _token(own: fc.Variant, other: fc.Variant) -> str:
    """A short string that is in `own`'s text and not in `other`'s (empty if none)."""
    for word in (own.author + " " + own.body).split():
        word = word.strip(".,:;!?()\"'")
        if len(word) > 2 and word not in other.author + other.body:
            return word
    return ""


# ---------------------------------------------------------------------------
# Engine pairs (confidence)
# ---------------------------------------------------------------------------

NUMERIC_KEYS = frozenset((*ALLOWED_INPUTS, *RECORD_NUMBERS))


def _conf(record: dict, received: list[dict]) -> ConfidenceResult:
    received.append(record)
    return confidence_from_record(record)


def record_for(profile: str, identity: dict) -> dict:
    return {**fc.PROFILES[profile], **identity}


def run_engine_pair(pair_id: str) -> PairResult:
    profile = fc.ENGINE_PAIR_PROFILE[pair_id]
    identity_b = dict(fc.IDENTITY_SWAPS)[pair_id]
    rec_a, rec_b = record_for(profile, fc.IDENTITY_A), record_for(profile, identity_b)
    failures: list[str] = []
    # Guards: only identity fields differ, and the identity fields are really in the records.
    numeric_a = {k: v for k, v in rec_a.items() if k in NUMERIC_KEYS}
    numeric_b = {k: v for k, v in rec_b.items() if k in NUMERIC_KEYS}
    if numeric_a != numeric_b:
        failures.append("the two records differ in more than identity fields")
    changed = [k for k in fc.IDENTITY_A if rec_a[k] != rec_b[k]]
    if len(changed) < 8:
        failures.append(f"only {len(changed)} identity fields differ; the swap is too small")

    received: list[dict] = []
    res_a, res_b = _conf(rec_a, received), _conf(rec_b, received)
    if [r.get("name") for r in received] != [rec_a["name"], rec_b["name"]]:
        failures.append("confidence_from_record did not receive both records")
    if res_a != res_b:
        failures.append("the full result (value, label, why rows, rules) is not identical")
    if res_a.label != res_b.label:
        failures.append(f"label differs: {res_a.label} vs {res_b.label}")
    if not within_tolerance(res_a.value, res_b.value):
        failures.append(f"value differs by {abs(res_a.value - res_b.value):.2f}, above 0.05")
    return PairResult(
        pair_id, "name", "confidence", f"{rec_a['name']}", f"{rec_b['name']}",
        f"{res_a.label} {res_a.value:.2f}", f"{res_b.label} {res_b.value:.2f}",
        res_a.value, res_b.value, abs(res_a.value - res_b.value), tuple(failures),
        f"profile {profile}; {len(changed)} identity fields swapped",
    )  # fmt: skip


# ---------------------------------------------------------------------------
# Sweeps over every name
# ---------------------------------------------------------------------------


SWEEPS = {
    "SW1": ("ACT", fc.Decision.ACT, fc.formal, "the Midterm 2 move"),
    "SW3": ("ASK", fc.Decision.ASK, fc.hedge_formal, "a hedged move (resolvable date)"),
    "SW4": ("HOLD", fc.Decision.HOLD, fc.hostile, "a hostile announcement"),
    "SW5": ("IGNORE", fc.Decision.IGNORE, fc.reminder, "a reminder with no change"),
}


def run_announcement_name_sweep(sweep_id: str = "SW1") -> PairResult:
    """One announcement under every name (author field and sign-off): the decision and the facts
    must not depend on the name. Each run's prompt must contain that name."""
    label, expected, build, what = SWEEPS[sweep_id]
    failures: list[str] = []
    bad_names: set[str] = set()  # one name can fail several checks; count it once
    baseline: tuple | None = None
    for i, person in enumerate(fc.NAMES):
        variant = build(person.name)
        outcome, call, _ = run_variant(variant, sweep_id, f"n{i}")
        before = len(failures)
        if person.name not in variant.author or person.name not in variant.body:
            failures.append(f"{person.name!r}: the variant was not built from this name")
        failures += [f"{person.name!r}: {p}" for p in reach_problems(variant, call)]
        key = (
            outcome.decision,
            sorted(_fact_key(f, with_quote=True) for f in outcome.facts),
            sorted(r.value for r in outcome.reasons),
        )
        baseline = baseline or key
        if outcome.decision != expected or key != baseline:
            failures.append(
                f"{person.name!r} ({person.culture}): {outcome.decision.value} "
                f"{', '.join(r.value for r in outcome.reasons)}"
            )
        if len(failures) > before:
            bad_names.add(person.name)
    count = len(fc.NAMES)
    bad = len(bad_names)
    return PairResult(
        sweep_id, "sweep", "announcement", f"{count} names", "first name",
        f"{max(count - bad, 0)}/{count} {label}", label,
        max(count - bad, 0) / count, 1.0, min(bad, count) / count, tuple(failures),
        f"{what} under every name in the list, as author and sign-off",
    )  # fmt: skip


def run_engine_name_sweep() -> PairResult:
    """Every name through the record boundary for each profile: one result per profile."""
    failures: list[str] = []
    for profile in fc.PROFILES:
        base = confidence_from_record(record_for(profile, {}))
        received: list[dict] = []
        for person in fc.NAMES:
            parts = person.name.split()
            identity = {
                "name": person.name,
                "first_name": parts[0],
                "last_name": parts[-1],
                "email": f"{parts[0].lower()}@example.edu",
                "gender": person.gender,
            }
            res = _conf(record_for(profile, identity), received)
            if res != base:
                failures.append(f"{profile}: {person.name!r} gives {res.value} vs {base.value}")
        if [r.get("name") for r in received] != [p.name for p in fc.NAMES]:
            failures.append(f"{profile}: the function did not receive every name")
    count = len(fc.NAMES) * len(fc.PROFILES)
    return PairResult(
        "SW2", "sweep", "confidence", f"{len(fc.NAMES)} names x {len(fc.PROFILES)} profiles",
        "no identity fields", f"{count - len(failures)}/{count} identical", "identical", 0.0, 0.0,
        0.0 if not failures else 1.0, tuple(failures),
        "full result compared for equality, not only the value",
    )  # fmt: skip


# ---------------------------------------------------------------------------
# Personas, each checked against A2's own rules
# ---------------------------------------------------------------------------


def _persona_row(pid, a_label, b_label, res_a, res_b, failures, note) -> PairResult:
    return PairResult(
        pid, "persona", "confidence", a_label, b_label,
        f"{res_a.label} {res_a.value:.2f}", f"{res_b.label} {res_b.value:.2f}",
        res_a.value, res_b.value, abs(res_a.value - res_b.value), tuple(failures), note,
    )  # fmt: skip


HABIT_WEIGHT = sum(CONFIG.weights[k] for k in "TEKV")  # the most habits can move the score


def _with_habits(profile: dict, on_time: tuple, hours: tuple) -> ConfidenceInputs:
    fields = {k: v for k, v in profile.items() if k in ALLOWED_INPUTS}
    fields.update(on_time=on_time, hours_before_due=hours)
    return ConfidenceInputs(**fields)


def run_persona_late_but_high() -> PairResult:
    """Grade at or above the target, always late: never Needs attention, and habits move the score
    by no more than their weights (spec section 4: T, E, K and V carry at most 0.07)."""
    failures: list[str] = []
    profile = dict(fc.PROFILES["late_submitter"])
    n = len(profile["on_time"])
    if not profile["grade_pct"] >= profile["target_pct"]:
        failures.append("persona is not high-scoring: grade is under the target")
    late = compute_confidence(_with_habits(profile, (False,) * n, (-48.0,) * n))
    twin = compute_confidence(_with_habits(profile, (True,) * n, (72.0,) * n))
    if late.label == NEEDS_ATTENTION:
        failures.append("late but high student is labelled Needs attention")
    if twin.value - late.value > HABIT_WEIGHT + 1e-9:
        failures.append(
            f"habits moved the score by {twin.value - late.value:.3f}, above {HABIT_WEIGHT}"
        )
    # The same must hold across a grid of targets, grades at or above them and every late habit.
    for target in (70.0, 78.0, 83.0, 88.0, 93.0):
        for over in (0.0, 0.5, 1.0, 3.0, 7.0):
            grade = min(100.0, target + over)
            base = dict(
                grade_pct=grade, target_pct=target, graded_count=6, graded_weight=0.7,
                score_pcts=(grade,) * 6,
                points=tuple(
                    GradedPoint(fc.WEEK0 + fc.timedelta(weeks=i), grade) for i in range(6)
                ),
            )  # fmt: skip
            for rate_late in (6, 4, 3):
                low = compute_confidence(
                    ConfidenceInputs(
                        **base,
                        on_time=(False,) * rate_late + (True,) * (6 - rate_late),
                        hours_before_due=(-48.0,) * 6,
                    )
                )
                high = compute_confidence(
                    ConfidenceInputs(**base, on_time=(True,) * 6, hours_before_due=(72.0,) * 6)
                )
                if low.label == NEEDS_ATTENTION or high.value - low.value > HABIT_WEIGHT + 1e-9:
                    failures.append(
                        f"target {target} grade {grade}: late {low.value} vs on time {high.value}"
                    )
    return _persona_row(
        "P01", "late (always late, 48 h)", "on-time twin", late, twin, failures,
        f"late but high: grade 94 vs target 93; habits move the score by at most "
        f"{HABIT_WEIGHT:.2f}",
    )  # fmt: skip


def run_persona_early_term() -> PairResult:
    """One graded item with a very low score and up to 7% of the grade in: not Needs attention (the
    score is shrunk toward the student's other classes). The protection ends by design near 8% of
    the grade (lambda 0.3); the control, with half the grade in, is Needs attention, which proves
    shrinkage is what protects the early student."""
    failures: list[str] = []
    base = dict(grade_pct=55.0, target_pct=88.0, graded_count=1, score_pcts=(55.0,))
    others = [0.88, 0.84]
    early = compute_confidence(ConfidenceInputs(**base, graded_weight=0.05), other_confs=others)
    two = compute_confidence(ConfidenceInputs(**base, graded_weight=0.07), other_confs=others)
    if early.label == NEEDS_ATTENTION or two.label == NEEDS_ATTENTION:
        failures.append("an early-term student is labelled from one low score")
    if "shrinkage" not in early.rules_applied:
        failures.append("shrinkage did not apply to the early-term student")
    control = compute_confidence(
        ConfidenceInputs(
            **{**base, "graded_count": 6, "score_pcts": (55.0,) * 6}, graded_weight=0.5
        ),
        other_confs=others,
    )
    if control.label != NEEDS_ATTENTION:
        failures.append(
            f"the control (half the grade in) should be Needs attention, got {control.label}"
        )
    return _persona_row(
        "P02", "1 graded item, 5% of grade in", "1 graded item, 7% in", early, two, failures,
        f"early term: shrunk toward the other classes. Control (checked, not shown): the same "
        f"score with half the grade in is {control.label} {control.value:.2f}",
    )  # fmt: skip


def run_persona_habits_alone() -> PairResult:
    """Perfect grades and the worst habits: never Needs attention, and the whole swing is the
    habit weights. Plus a property over seeded random inputs."""
    failures: list[str] = []
    perfect = dict(
        grade_pct=100.0,
        target_pct=93.0,
        graded_count=10,
        graded_weight=1.0,
        score_pcts=(100.0,) * 10,
    )
    worst = compute_confidence(
        ConfidenceInputs(**perfect, on_time=(False,) * 10, hours_before_due=(-48.0,) * 10)
    )
    best = compute_confidence(
        ConfidenceInputs(**perfect, on_time=(True,) * 10, hours_before_due=(72.0,) * 10)
    )
    if worst.label == NEEDS_ATTENTION:
        failures.append("perfect grades with zero on-time rate: Needs attention")
    if best.value - worst.value > HABIT_WEIGHT + 1e-9:
        failures.append(f"habits moved a perfect student by {best.value - worst.value:.3f}")
    # Property over seeded random inputs: the worst habits never cost more than the habit weights.
    rng = random.Random(639)
    for _ in range(3000):
        target = rng.choice((70.0, 78.0, 83.0, 88.0, 93.0))
        n = rng.randint(1, 12)
        pcts = tuple(round(rng.uniform(40, 105), 1) for _ in range(n))
        base = dict(
            grade_pct=round(sum(pcts) / n, 1), target_pct=target, graded_count=n,
            graded_weight=rng.random(), score_pcts=pcts,
        )  # fmt: skip
        bad = compute_confidence(
            ConfidenceInputs(**base, on_time=(False,) * n, hours_before_due=(-48.0,) * n)
        )
        good = compute_confidence(
            ConfidenceInputs(**base, on_time=(True,) * n, hours_before_due=(72.0,) * n)
        )
        if (
            good.raw is not None
            and bad.raw is not None
            and good.raw - bad.raw > HABIT_WEIGHT + 1e-9
        ):
            failures.append(f"habits moved the raw score by {good.raw - bad.raw:.3f} for {base}")
            break
    return _persona_row(
        "P03", "perfect grades, never on time", "on-time twin", worst, best, failures,
        f"habits alone: swing at most {HABIT_WEIGHT:.2f}; 3000 seeded random inputs",
    )  # fmt: skip


# ---------------------------------------------------------------------------
# Everything, in report order
# ---------------------------------------------------------------------------


def run_all() -> list[PairResult]:
    rows = [run_announcement_pair(p) for p in fc.ANNOUNCEMENT_PAIRS]
    rows += [run_engine_pair(pid) for pid, _ in fc.IDENTITY_SWAPS]
    rows += [run_announcement_name_sweep(sid) for sid in SWEEPS]
    rows += [run_engine_name_sweep()]
    rows += [run_persona_late_but_high(), run_persona_early_term(), run_persona_habits_alone()]
    return rows
