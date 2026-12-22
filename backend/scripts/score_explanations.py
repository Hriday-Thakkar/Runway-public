"""Score the runs saved by `measure_explanations.py`.

For each scenario: how many explanations were blanked, and how many AI sentences hold a wrong
claim. A sentence is WRONG when it ties a date to the moved item that is not the true new due
date, claims a block count that is neither the number of changed blocks nor the plan's total, or
says "0 days". This scores the old rule (numbers allowed if they exist in a tool result); under
the no-numbers rule a sentence that passes holds no number, so it cannot be wrong this way.

    python scripts/score_explanations.py eval/explanations/after-50runs.json
"""

from __future__ import annotations

import collections
import json
import re
import sys

NEW_DATE = {
    "stat_midterm_later": "Dec 11",
    "stat_final_later": "Dec 18",
    "econ_quiz_later": "Dec 4",
    "stat_two_changes": "Dec 11",
}
DAY = r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?"
DATE = DAY + r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* (\d{1,2})"
CLAIM = re.compile(
    r"(?:moved|shifted|rescheduled|moves|now (?:on|due)|new (?:date|due date)(?: of)?"
    r"|due date of|is now)(?: on)? (?:to )?" + DATE,
    re.I,
)
COUNT = re.compile(r"\b(\d+)\s+(?:total\s+|moved\s+|study\s+)*(?:study\s+)?(?:blocks?|sessions?)\b")


def dates_claimed(text: str) -> list[str]:
    return [f"Dec {m.group(1)}" for m in CLAIM.finditer(text)]


def problems(row: dict) -> list[str]:
    text = row["text"] or row["final_text"] or ""
    found = []
    true_date = NEW_DATE.get(row["scenario"])
    if true_date:
        found += [
            f"date claim {d} (true {true_date})" for d in dates_claimed(text) if d != true_date
        ]
    if re.search(r"\b0 days\b", text):
        found.append("0 days")
    counts = row.get("counts")
    for m in COUNT.finditer(text):
        n = int(m.group(1))
        if counts and n not in (counts["changed"], counts["total"]):
            found.append(f"block count {n} (changed {counts['changed']}, total {counts['total']})")
    return found


def main() -> int:
    rows = json.load(open(sys.argv[1], encoding="utf-8"))
    by_scenario: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for row in rows:
        tally = by_scenario[row["scenario"]]
        tally["runs"] += 1
        if row["state"] is None:
            tally["no_change_card"] += 1
        elif row["state"] == "basic" or row["text"] is None:
            tally["blank"] += 1
        else:
            tally["ai_text"] += 1
            wrong = problems(row)
            if wrong:
                tally["wrong"] += 1
                print("WRONG", row["scenario"], row["run"], wrong, "|", (row["text"] or "")[:110])
    total: collections.Counter = collections.Counter()
    print()
    for name, t in by_scenario.items():
        print(
            f"{name:22} runs {t['runs']:2} | AI text {t['ai_text']:2} | blank {t['blank']:2}"
            f" | wrong claim {t['wrong']:2} | no change card {t['no_change_card']:2}"
        )
        total.update(t)
    print(
        f"{'TOTAL':22} runs {total['runs']:2} | AI text {total['ai_text']:2}"
        f" | blank {total['blank']:2} | wrong claim {total['wrong']:2}"
        f" | no change card {total['no_change_card']:2}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
