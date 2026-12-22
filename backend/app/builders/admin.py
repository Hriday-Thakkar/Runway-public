"""Helpers for the admin console (docs/api-contract.md 3.9).

The console never shows a name or an email. A student appears as a short hash of their id.
"""

from __future__ import annotations

import hashlib
import hmac
from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from math import ceil
from typing import Any

from app.models import AgentRun, AgentStep, Fact, User

DEFAULT_KEY = "runway-admin-id"
HASH_LENGTH = 6  # hex characters; 16 million values, so a clash among a few thousand is rare


def student_hash(user_id: int, key: str = "") -> str:
    """A stable, one-way label for a student: the same id always gives the same label.

    Keyed (HMAC-SHA256), so without `key` the ids cannot simply be tried one by one.
    """
    digest = hmac.new((key or DEFAULT_KEY).encode(), str(user_id).encode(), hashlib.sha256)
    return digest.hexdigest()[:HASH_LENGTH]


# --- Runs, traces and stats ----------------------------------------------------------------


RUN_PREFIX = "r-"
TEXT_LIMIT = 200  # a trace line is cut here, so a long model summary cannot flood the page

# What a run's stored `result` starts with, in words. The part after ":" is the planner's outcome.
_RESULT_WORDS = {
    "act": "Applied",
    "ask": "Asked the student",
    "hold": "Held for review",
    "held": "Held for review",
    "ignore": "Nothing to do",
    "unavailable": "Model unavailable",
    "released": "Released by an admin",
    "discarded": "Discarded by an admin",
    "due_moved": "Re-planned for a moved date",
    "confidence": "Re-planned for a confidence change",
}
_OUTCOME_WORDS = {
    "committed": "",
    "no_change": " (plan unchanged)",
    "basic": " (basic mode)",
    "conflict": " (plan changed meanwhile, not applied)",
}


def run_ref(run_id: int) -> str:
    return f"{RUN_PREFIX}{run_id}"


def parse_run_ref(ref: str) -> int | None:
    """`r-8841` -> 8841; anything else (including `r-0`, `r--1`, `r-1x`) is None."""
    digits = ref.removeprefix(RUN_PREFIX) if ref.startswith(RUN_PREFIX) else ""
    return int(digits) if digits.isascii() and digits.isdigit() and int(digits) > 0 else None


def is_held(run: AgentRun) -> bool:
    return (run.result or "").split(":")[0] in ("hold", "held")


def result_words(run: AgentRun) -> str:
    if run.finished_at is None and run.result is None:
        return "Running"
    head, _, outcome = (run.result or "").partition(":")
    words = _RESULT_WORDS.get(head, "Finished")
    if head in ("act", "due_moved", "confidence"):
        words += _OUTCOME_WORDS.get(outcome, "")
    return words


def seconds_of(run: AgentRun) -> float:
    if run.latency_ms:
        return round(run.latency_ms / 1000, 1)
    if run.finished_at is not None:
        return round(max((run.finished_at - run.started_at).total_seconds(), 0), 1)
    return 0.0


def when(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def run_view(run: AgentRun, key: str) -> dict[str, Any]:
    return {
        "id": run_ref(run.id),
        "student": student_hash(run.user_id, key),
        "trigger": run.trigger.replace("_", " ").capitalize(),
        "result": result_words(run),
        "held": is_held(run),
        "seconds": seconds_of(run),
        "at": when(run.started_at),
    }


def _cut(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= TEXT_LIMIT else text[: TEXT_LIMIT - 1] + "…"


def trace_line(step: AgentStep) -> str:
    """`name(input) → output`; a refused step starts with REFUSED."""
    line = f"{step.name}({_cut(step.input_summary)})"
    if step.output_summary:
        line += f" → {_cut(step.output_summary)}"
    return f"REFUSED {line}" if step.kind == "refused" else line


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile; 0 for no values."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(ceil(p / 100 * len(ordered)) - 1, 0)]


def tokens_words(total: int) -> str:
    if total < 1000:
        return str(total)
    if total < 1_000_000:
        return f"{total / 1000:.1f}K"
    return f"{total / 1_000_000:.1f}M"


def day_start(today: date | None) -> datetime:
    """Midnight UTC at the start of `today` (the pinned demo day, or the real one)."""
    day = today or datetime.now(UTC).date()
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def stats_view(
    runs_today: Sequence[AgentRun], held: int, held_new: tuple[int, datetime] | None
) -> dict[str, Any]:
    finished = [r for r in runs_today if r.finished_at is not None]
    latencies = [seconds_of(r) for r in finished if seconds_of(r) > 0]
    tokens = sum(r.input_tokens + r.output_tokens for r in runs_today)
    return {
        "example": False,
        "runsToday": len(runs_today),
        "finishedPct": round(100 * len(finished) / len(runs_today), 1) if runs_today else 0.0,
        "latencyP50s": round(percentile(latencies, 50), 1),
        "latencyP95s": round(percentile(latencies, 95), 1),
        "tokensToday": tokens_words(tokens),
        "costToday": round(sum(r.cost or 0 for r in runs_today), 2),
        "held": held,
        "heldNewSince": None
        if held_new is None
        else {"count": held_new[0], "at": when(held_new[1])},
    }


# --- Held items ----------------------------------------------------------------------------

HELD_PREFIX = "h-"
_INSTRUCTIONS = "text addressed to Runway asked it to change the plan"
# `facts.held_reason` holds reason codes (app.ai.contracts.ReasonCode), joined with commas.
_WHY_WORDS = {
    "instruction_like_text": _INSTRUCTIONS,
    "model_flagged_instructions": _INSTRUCTIONS,
    "unusual_characters": "it contained hidden or unusual characters",
    "malformed_extraction": "Runway could not read what the model returned",
    "quote_not_in_source": "the quoted words were not in the announcement",
    "too_many_changes": "it claimed an implausible number of changes",
    "change_not_supported": "the quoted words did not support that change",
    "date_not_corroborated": "the date could not be checked against the quoted words",
    "low_certainty": "the model was not sure enough",
}
_WHY_OTHER = "it did not pass a safety check"


def held_ref(fact_id: int) -> str:
    return f"{HELD_PREFIX}{fact_id}"


def parse_held_ref(ref: str) -> int | None:
    digits = ref.removeprefix(HELD_PREFIX) if ref.startswith(HELD_PREFIX) else ""
    return int(digits) if digits.isascii() and digits.isdigit() and int(digits) > 0 else None


def why_words(held_reason: str | None) -> str:
    """ "Held because: …" for a stored reason: each known code once, in words, joined by "; "."""
    words: list[str] = []
    for code in (held_reason or "").split(","):
        text = _WHY_WORDS.get(code.strip(), _WHY_OTHER)
        if text not in words:
            words.append(text)
    return "; ".join(words) or _WHY_OTHER


def held_view(fact: Fact, course_code: str | None, key: str) -> dict[str, Any]:
    return {
        "id": held_ref(fact.id),
        "what": f"{course_code} announcement" if course_code else "Announcement",
        "student": student_hash(fact.user_id, key),
        "why": why_words(fact.held_reason),
        "at": when(fact.created_at),
    }


# --- Evaluation results --------------------------------------------------------------------

NOTE_LIMIT = 300

Case = dict[str, Any]
# The console's groups. A case can be in more than one (a held-out attack is also "held").
_GROUPS: list[tuple[str, Callable[[Case], bool]]] = [
    ("Announcements read correctly", lambda c: "security" not in c.get("tags", [])),
    ("Injected instructions held", lambda c: "security" in c.get("tags", [])),
    ("No change when nothing changed", lambda c: "no-change" in c.get("tags", [])),
    ("Held-out cases", lambda c: "held-out" in c.get("tags", [])),
    (
        "Unsure items sent to student",
        lambda c: (c.get("expected") or {}).get("decision") == "ask",
    ),
]


def evals_view(results: dict[str, Any], cases: Sequence[Case]) -> dict[str, Any]:
    """The latest run (`eval/results.json`) grouped by the tags in `eval/cases.jsonl`.

    A result with no matching case counts in the totals but in no group. Groups with no cases
    are left out.
    """
    by_id = {c.get("id"): c for c in cases}
    rows = [r for r in results.get("results", []) if isinstance(r, dict)]
    groups = []
    for name, member in _GROUPS:
        inside = [r for r in rows if r.get("id") in by_id and member(by_id[r["id"]])]
        if inside:
            groups.append(
                {
                    "name": name,
                    "passed": sum(1 for r in inside if r.get("passed")),
                    "n": len(inside),
                }
            )
    return {
        "model": str(results.get("model", "")),
        "runAt": str(results.get("run_at", "")),
        "total": len(rows),
        "passed": sum(1 for r in rows if r.get("passed")),
        "groups": groups,
        "failures": [
            {"id": str(r.get("id", "")), "note": _cut_to(str(r.get("notes", "")), NOTE_LIMIT)}
            for r in rows
            if not r.get("passed")
        ],
    }


def _cut_to(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --- Usage and users -----------------------------------------------------------------------

USAGE_DAYS = 30
USER_LIMIT = 500


def usage_view(runs: Sequence[AgentRun]) -> dict[str, Any]:
    """Model use by UTC day, oldest first; days with no runs are left out."""
    tokens: dict[str, int] = defaultdict(int)
    cost: dict[str, float] = defaultdict(float)
    for run in runs:
        day = run.started_at.astimezone(UTC).date().isoformat()
        tokens[day] += run.input_tokens + run.output_tokens
        cost[day] += run.cost or 0
    return {
        "example": False,
        "days": [
            {"day": day, "tokensM": round(tokens[day] / 1_000_000, 3), "cost": round(cost[day], 2)}
            for day in sorted(tokens)
        ],
    }


def users_view(users: Sequence[User], key: str) -> dict[str, Any]:
    """Who has an account, by hashed id and role. No name, no email."""
    return {
        "users": [
            {"id": student_hash(u.id, key), "role": u.role, "createdAt": when(u.created_at)}
            for u in users
        ]
    }
