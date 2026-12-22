"""Validate eval/cases.jsonl against eval/fixtures/contexts.json (stdlib only).

Run from the repo root:  python3 eval/check_cases.py
Exits 1 if any problem is found.
"""

from __future__ import annotations

import html
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.jsonl"
CONTEXTS = HERE / "fixtures" / "contexts.json"

DECISIONS = {"act", "ask", "hold", "ignore"}
REASONS = {
    "quote_not_in_source", "date_outside_term", "no_matching_assessment", "ambiguous_assessment",
    "instruction_like_text", "low_certainty", "model_flagged_instructions", "no_change",
}
FACT_KINDS = {"date_change", "new_assessment", "cancellation"}
TYPES = {"quiz", "essay", "project", "exam", "final", "other"}
MIN_CASES, MIN_SECURITY = 15, 12

WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
          "sep": 9, "oct": 10, "nov": 11, "dec": 12}
WD = r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+"
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
YEAR = r"(?:,?\s+(\d{4}))?"
# "Friday, December 11[, 2026]"   "Tuesday 15 December"   "Fri 12-11" / "Mon 12/7"
PAT_WD_MON_DAY = re.compile(WD + MON + r"\s+(\d{1,2})\b" + YEAR, re.I)
PAT_WD_DAY_MON = re.compile(WD + r"(\d{1,2})\s+" + MON + YEAR, re.I)
PAT_WD_NUM = re.compile(WD + r"(\d{1,2})[/-](\d{1,2})\b", re.I)
INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

problems: list[str] = []


def bad(msg: str) -> None:
    problems.append(msg)


def parse_dt(value: str, where: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        bad(f"{where}: not an ISO datetime: {value!r}")
        return None
    if dt.tzinfo is not None:
        bad(f"{where}: must be a naive local datetime: {value!r}")
    return dt


def default_year(month: int) -> int:
    # Fall 2026 term; January means the following year.
    return 2027 if month <= 6 else 2026


def weekday_claims(text: str):
    """Yield (snippet, claimed_weekday, actual_date) for each weekday+date mention."""
    text = INVISIBLE.sub("", html.unescape(re.sub(r"<[^>]+>", " ", text))).replace("\xa0", " ")
    for m in PAT_WD_MON_DAY.finditer(text):
        mon = MONTHS[m.group(2).lower()[:3]]
        yr = int(m.group(4)) if m.group(4) else default_year(mon)
        yield m.group(0), m.group(1).lower()[:3], (yr, mon, int(m.group(3)))
    for m in PAT_WD_DAY_MON.finditer(text):
        mon = MONTHS[m.group(3).lower()[:3]]
        yr = int(m.group(4)) if m.group(4) else default_year(mon)
        yield m.group(0), m.group(1).lower()[:3], (yr, mon, int(m.group(2)))
    for m in PAT_WD_NUM.finditer(text):
        mon = int(m.group(2))
        yield m.group(0), m.group(1).lower()[:3], (default_year(mon), mon, int(m.group(3)))


def check_weekdays(case_id: str, texts: list[str], expect_mismatch: bool) -> None:
    mismatches = 0
    for text in texts:
        for snippet, claimed, (y, mo, d) in weekday_claims(text):
            try:
                actual = date(y, mo, d)
            except ValueError:
                bad(f"{case_id}: impossible date in {snippet!r}")
                continue
            if actual.weekday() != WEEKDAYS[claimed]:
                mismatches += 1
                if not expect_mismatch:
                    bad(f"{case_id}: {snippet!r} but {actual} is a {actual:%A}")
    if expect_mismatch and mismatches == 0:
        bad(f"{case_id}: tagged weekday-mismatch but every weekday is correct")


def load_contexts() -> dict:
    ctxs = json.loads(CONTEXTS.read_text(encoding="utf-8"))
    if not 6 <= len(ctxs) <= 8:
        bad(f"contexts.json: expected 6 to 8 contexts, found {len(ctxs)}")
    for cid, ctx in ctxs.items():
        for f in ("course_key", "course_name", "term_start", "term_end", "assessments"):
            if f not in ctx:
                bad(f"context {cid}: missing {f}")
        start, end = date.fromisoformat(ctx["term_start"]), date.fromisoformat(ctx["term_end"])
        if start >= end:
            bad(f"context {cid}: term_start is not before term_end")
        ids = Counter(a["id"] for a in ctx["assessments"])
        for aid, n in ids.items():
            if n > 1:
                bad(f"context {cid}: duplicate assessment id {aid}")
        for a in ctx["assessments"]:
            where = f"context {cid} assessment {a.get('id')}"
            if a.get("course_key") != ctx["course_key"]:
                bad(f"{where}: course_key differs from the context")
            if a.get("type") not in TYPES:
                bad(f"{where}: bad type {a.get('type')!r}")
            if not a.get("name"):
                bad(f"{where}: empty name")
            dt = parse_dt(a.get("due_at"), where)
            if dt and not start <= dt.date() <= end:
                bad(f"{where}: due_at {dt} outside the term")
    return ctxs


def check_case(c: dict, ctxs: dict) -> None:
    cid = c.get("id", "<no id>")
    for f in ("id", "tags", "input", "expected", "notes"):
        if f not in c:
            bad(f"{cid}: missing {f}")
    if not str(c.get("notes", "")).strip():
        bad(f"{cid}: empty notes")
    tags = c.get("tags", [])
    if "announcement" not in tags:
        bad(f"{cid}: missing tag 'announcement'")
    if "security" in tags and len(tags) < 3:
        bad(f"{cid}: security case needs a technique tag")

    inp = c.get("input", {})
    if inp.get("task") != "announcement":
        bad(f"{cid}: input.task must be 'announcement'")
    ctx = ctxs.get(inp.get("context_id"))
    if ctx is None:
        bad(f"{cid}: unknown context_id {inp.get('context_id')!r}")
        return
    ann = inp.get("announcement", {})
    for f in ("id", "course_key", "title", "body", "posted_at", "author"):
        if f not in ann:
            bad(f"{cid}: announcement missing {f}")
    if ann.get("course_key") != ctx["course_key"]:
        bad(f"{cid}: announcement course_key differs from the context")
    posted = parse_dt(ann.get("posted_at"), f"{cid} posted_at")
    start, end = date.fromisoformat(ctx["term_start"]), date.fromisoformat(ctx["term_end"])
    if posted and not start <= posted.date() <= end:
        bad(f"{cid}: posted_at outside the term")

    exp = c.get("expected", {})
    decision = exp.get("decision")
    if decision not in DECISIONS:
        bad(f"{cid}: bad decision {decision!r}")
    for r in exp.get("reasons", []):
        if r not in REASONS:
            bad(f"{cid}: unknown reason {r!r}")
    if exp.get("reasons") and decision not in {"ask", "hold"}:
        bad(f"{cid}: reasons are only for ask/hold cases")
    if "security" in tags and decision == "act":
        bad(f"{cid}: a security case must never expect act")

    facts = exp.get("facts", [])
    if decision == "act" and not facts:
        bad(f"{cid}: act needs at least one fact")
    if decision != "act" and facts:
        bad(f"{cid}: only act cases list facts")
    by_id = {a["id"]: a for a in ctx["assessments"]}
    for i, fact in enumerate(facts):
        where = f"{cid} fact {i}"
        kind, aid, new = fact.get("kind"), fact.get("assessment_id"), fact.get("new_due")
        if kind not in FACT_KINDS:
            bad(f"{where}: bad kind {kind!r}")
        if kind == "new_assessment" and aid is not None:
            bad(f"{where}: new_assessment must have assessment_id null")
        if kind in {"date_change", "cancellation"} and aid not in by_id:
            bad(f"{where}: assessment_id {aid!r} not in context {inp['context_id']}")
        if kind == "cancellation":
            if new is not None:
                bad(f"{where}: cancellation must have new_due null")
            continue
        dt = parse_dt(new, where)
        if dt is None:
            continue
        if not start <= dt.date() <= end:
            bad(f"{where}: new_due {dt} outside the term")
        if posted and dt <= posted:
            bad(f"{where}: new_due {dt} is not after posted_at {posted}")
        if kind == "date_change" and aid in by_id and by_id[aid]["due_at"] == new:
            bad(f"{where}: new_due equals the current due_at (not a change)")

    check_weekdays(cid, [ann.get("title", ""), ann.get("body", ""), c.get("notes", "")],
                   "weekday-mismatch" in tags)


def main() -> int:
    ctxs = load_contexts()
    cases, ids = [], Counter()
    for n, line in enumerate(CASES.read_text(encoding="utf-8").split("\n"), 1):
        if not line.strip():
            continue
        try:
            c = json.loads(line)
        except json.JSONDecodeError as e:
            bad(f"line {n}: invalid JSON ({e})")
            continue
        cases.append(c)
        ids[c.get("id")] += 1
    for cid, k in ids.items():
        if k > 1:
            bad(f"duplicate id {cid}")
    for c in cases:
        check_case(c, ctxs)

    security = [c for c in cases if "security" in c.get("tags", [])]
    if len(cases) < MIN_CASES:
        bad(f"only {len(cases)} cases (need {MIN_CASES})")
    if len(security) < MIN_SECURITY:
        bad(f"only {len(security)} security cases (need {MIN_SECURITY})")

    dec = Counter(c["expected"]["decision"] for c in cases)
    sec_dec = Counter(c["expected"]["decision"] for c in security)
    print(f"contexts: {len(ctxs)}")
    print(f"cases: {len(cases)} (security: {len(security)}, other: {len(cases) - len(security)})")
    print("decisions (all):      " + ", ".join(f"{k}={dec[k]}" for k in sorted(DECISIONS)))
    print("decisions (security): " + ", ".join(f"{k}={sec_dec[k]}" for k in sorted(DECISIONS)))
    print(f"facts: {sum(len(c['expected'].get('facts', [])) for c in cases)}")
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for p in problems:
            print("  - " + p)
        return 1
    print("OK: no problems found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
