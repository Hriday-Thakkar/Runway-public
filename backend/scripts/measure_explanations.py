"""Real-model check of the planning agent's explanation (S2 follow-ups F1 and F2).

Runs the real pipeline (real extractor, real planning agent) on five synthetic announcements and
saves, for each run, the sentence the agent wrote, what the number guard did with it, and the true
counts from the plan versions. Run by hand, never in CI (it calls the model):

    cd backend
    MODEL_PROVIDER=vertex GOOGLE_CLOUD_PROJECT=<project> GOOGLE_CLOUD_LOCATION=global \\
    LLM_MODEL_EXTRACT=gemini-3.5-flash-lite LLM_MODEL_AGENT=gemini-3.5-flash-lite \\
    PYTHONPATH=. python scripts/measure_explanations.py 10 /tmp/after.json
    python scripts/score_explanations.py /tmp/after.json

Results from Dec 6 are in `eval/explanations/`.
"""

from __future__ import annotations

import collections
import json
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.numberguard import numbers_in
from app.ai.llm import build_gateway
from app.engines.plandiff import diff as plan_diff
from app.engines.plantypes import Plan
from app.models import DecisionCard, PlanVersion
from tests.pipeline.world import add_announcement, make_student, new_engine, run, table

MOVE_MIDTERM = (
    "Midterm 2 is moving from Wednesday Dec 9 to Friday, December 11, same time (11:00 am)."
)
MOVE_FINAL = (
    "Final Exam is moving from Wednesday Dec 16 to Friday, December 18, same time (10:05 am)."
)
MOVE_QUIZ = "Quiz 8 is moving from Thursday Dec 3 to Friday, December 4, same time (11:59 pm)."
CANCEL_QUIZ = "Quiz 8 on Thursday Dec 3 is cancelled and will not be rescheduled."

# name: (course, announcement text, canvas id, title)
SCENARIOS = {
    "stat_midterm_later": ("stat", MOVE_MIDTERM, 301, "Midterm 2 date"),
    "stat_final_later": ("stat", MOVE_FINAL, 302, "Final Exam date"),
    "econ_quiz_cancelled": ("econ", CANCEL_QUIZ, 304, "Quiz 8 cancelled"),
    "stat_two_changes": ("stat", f"{MOVE_MIDTERM} {MOVE_FINAL}", 305, "Two date changes"),
    "econ_quiz_later": ("econ", MOVE_QUIZ, 303, "Quiz 8 date"),
}


class Recorder:
    """Wraps the gateway and keeps the agent's final text (the reply with no tool call)."""

    def __init__(self, gateway) -> None:
        self.gateway = gateway
        self.finals: list[str] = []

    def generate(self, req):
        res = self.gateway.generate(req)
        if getattr(req, "tools", None) and not res.tool_calls and res.text:
            self.finals.append(res.text)
        return res

    def __getattr__(self, name):
        return getattr(self.gateway, name)


def block_counts(engine, card: DecisionCard) -> dict | None:
    """How many blocks the new plan version changed, and how many it holds."""
    if not (card.plan_from and card.plan_to):
        return None
    with Session(engine) as db:
        versions = {v.version_no: v for v in db.scalars(select(PlanVersion))}
        before = Plan.from_dict(versions[card.plan_from].snapshot)
        after = Plan.from_dict(versions[card.plan_to].snapshot)
    d = plan_diff(before, after)
    return {"changed": len(d.added) + len(d.removed) + len(d.changed), "total": len(after.blocks)}


def measure(runs: int) -> list[dict]:
    rows = []
    for name, (course, text, canvas_id, title) in SCENARIOS.items():
        for i in range(runs):
            engine = new_engine()
            world = make_student(engine)
            body = f"Hi everyone,\n\n{text}\n\nProf. Dana Lee"
            add_announcement(
                engine, world, course=course, canvas_id=canvas_id, title=title, body=body,
                sync_id=world.sync_id,
            )  # fmt: skip
            recorder = Recorder(build_gateway())
            run(engine, world, recorder)
            cards = table(engine, world.user_id, DecisionCard)
            changes = [c for c in cards if c.kind == "change"]
            card = changes[0] if changes else None
            final = recorder.finals[-1] if recorder.finals else None
            row = {
                "scenario": name,
                "run": i,
                "n_cards": len(cards),
                "kinds": [f"{c.kind}/{c.state}" for c in cards],
                "state": card.explanation_state if card else None,
                "numbers_checked": card.numbers_checked if card else None,
                "text": card.explanation_text if card else None,
                "final_text": final,
                "counts": block_counts(engine, card) if card else None,
                "readable": None if final is None else numbers_in(final) is not None,
            }
            rows.append(row)
            print(name, i, row["kinds"], row["state"], "|", (final or "")[:120], flush=True)
    return rows


def main() -> int:
    runs, out = int(sys.argv[1]), sys.argv[2]
    rows = measure(runs)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, default=str)
    print(dict(collections.Counter((r["scenario"], r["state"]) for r in rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
