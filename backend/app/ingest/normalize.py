"""Pure helpers that turn payload values into column values (C3). No database, no model.

- `course_key("COMP SCI 400")` is `"CS"`: the subject before the course number, through a short
  abbreviation map; `"STAT 301"` is `"STAT"`. A key another course already uses gets the course
  number appended (`"STAT340"`). A stored course keeps its key: this runs on insert only.
- `color_key(key, used)`: the design has five class colours (`class-stat`, `class-engl`,
  `class-math`, `class-cs`, `class-econ`). A known key gets its own; any other course gets the
  first colour no other course of the student uses, then they repeat.
- `assessment_type(name, group_name, is_quiz)`: `final`, `exam`, `quiz`, `essay`, `project` or
  `other`, by the first rule that matches the assignment name, then the group name.
- Times: the database stores aware UTC instants (`UTCDateTime`); the pipeline converts them to the
  student's local time (`app/pipeline/timeutil.py`). Nothing here converts time zones.
- Text is never changed: Canvas text is stored byte for byte.
"""

from __future__ import annotations

import hashlib
import json
import re

from app.ingest.schemas import SyncPayload

KNOWN_COLORS = ("class-stat", "class-engl", "class-math", "class-cs", "class-econ")
# Subjects whose usual short form is not their first word.
SUBJECT_ABBREVIATIONS = {
    "COMP SCI": "CS",
    "COMPSCI": "CS",
    "COMPUTER SCIENCE": "CS",
    "MATHEMATICS": "MATH",
    "STATISTICS": "STAT",
    "ECONOMICS": "ECON",
    "ENGLISH": "ENGL",
}
MAX_KEY = 32

_COURSE = re.compile(r"^\s*(?P<subject>[A-Za-z][A-Za-z &/-]*?)\s*(?P<number>\d{2,4}[A-Za-z]?)\b")

# Ordered: the first match wins. "Final Portfolio" is a final, "Midterm Project" an exam.
_TYPE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    # "Final" alone is the final exam, but a "Final Project", "Final Paper" or "Final Project
    # Proposal" is the kind of work it names: typing those as finals cut Home's teaching weeks at
    # an October proposal ("Week 6 of 6" on a real account) and gave projects a final's prep time.
    (
        "final",
        re.compile(
            r"\bfinal\b(?!\s+(projects?|papers?|essays?|reports?|proposals?|presentations?"
            r"|drafts?|submissions?|milestones?|reflections?))",
            re.I,
        ),
    ),
    ("exam", re.compile(r"\b(mid-?term|exam|test|prelim)\b", re.I)),
    ("quiz", re.compile(r"\bquiz(zes)?\b", re.I)),
    ("essay", re.compile(r"\b(essay|paper|composition)s?\b", re.I)),
    ("project", re.compile(r"\bprojects?\b", re.I)),
)


def split_course_name(name: str) -> tuple[str, str]:
    """("STAT 301", "Intro to Statistical Methods") from "STAT 301: Intro to Statistical Methods".

    Canvas's course `name` is often only the code ("STAT 301"); then the title is the code too."""
    code, sep, title = name.partition(":")
    code, title = code.strip(), title.strip()
    if sep and code and title:
        return code[:64], title
    return name.strip()[:64], name.strip()


def course_key(name: str, taken: set[str] | frozenset[str] = frozenset()) -> str:
    """A short, unique key for a course, from its name or code."""
    code, _ = split_course_name(name)
    match = _COURSE.match(code)
    if match:
        subject = re.sub(r"\s+", " ", match["subject"]).upper()
        number = match["number"].upper()
    else:
        subject, number = re.sub(r"[^A-Za-z0-9]", "", code).upper() or "COURSE", ""
    subject = SUBJECT_ABBREVIATIONS.get(subject, subject)
    base = re.sub(r"[^A-Z0-9]", "", subject)[:MAX_KEY] or "COURSE"
    if base not in taken:
        return base

    def fit(stem: str, suffix: str) -> str:
        """`stem + suffix` cut to the column width, always keeping the whole suffix."""
        return stem[: MAX_KEY - len(suffix)] + suffix

    candidate = fit(base, number)
    if number and candidate not in taken:
        return candidate
    n = 2
    while fit(candidate, f"-{n}") in taken:
        n += 1
    return fit(candidate, f"-{n}")


def color_key(key: str, used: list[str] | tuple[str, ...] = ()) -> str:
    own = f"class-{key.lower()}"
    if own in KNOWN_COLORS:
        return own
    free = [c for c in KNOWN_COLORS if c not in used]
    if free:
        return free[0]
    return KNOWN_COLORS[len(used) % len(KNOWN_COLORS)]


def assessment_type(name: str, group_name: str | None = None, *, is_quiz: bool = False) -> str:
    for kind, pattern in _TYPE_RULES:
        if pattern.search(name):
            return kind
    if is_quiz:
        return "quiz"
    for kind, pattern in _TYPE_RULES:
        if group_name and pattern.search(group_name):
            return kind
    return "other"


def payload_hash(payload: SyncPayload) -> str:
    """sha256 of the payload in a canonical form (sorted keys), for `syncs.payload_hash`."""
    canonical = json.dumps(
        payload.model_dump(mode="json", by_alias=True),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8", "surrogatepass")).hexdigest()
