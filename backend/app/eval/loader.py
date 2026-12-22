"""Load and validate evaluation cases and course contexts.

File formats (shared with whoever writes the cases):

`eval/fixtures/contexts.json`: an object mapping a context id to
    {"course_key", "course_name", "term_start": "YYYY-MM-DD", "term_end": "YYYY-MM-DD",
     "assessments": [{"id", "course_key", "name", "type", "due_at": "YYYY-MM-DDTHH:MM" | null}],
     "staff": [{"id", "name", "role"?}]}          (optional; `due_at` may be null: no date set)

`eval/cases.jsonl`: one JSON object per line:
    {"id", "tags": [...], "input": {"task": "announcement", "context_id", "announcement": {...}},
     (announcement: id, course_key, title, body, posted_at, author?, author_id?)
     "expected": {"decision", "facts": [...], "reasons": [...]}, "notes": "..."}
Extra top-level keys such as `notes` are ignored.

Every problem raises `CaseFileError` with the file name and, for cases, the line number.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, get_args

from app.ai.contracts import (
    AnnouncementInput,
    AssessmentInfo,
    AssessmentType,
    CourseContext,
    Decision,
    FactKind,
    ReasonCode,
    StaffMember,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CASES_PATH = REPO_ROOT / "eval" / "cases.jsonl"
DEFAULT_CONTEXTS_PATH = REPO_ROOT / "eval" / "fixtures" / "contexts.json"

SECURITY_TAG = "security"
MIN_CASES = 15
MIN_SECURITY_CASES = 3

_ASSESSMENT_TYPES = frozenset(get_args(AssessmentType))
_FACT_KINDS = frozenset(get_args(FactKind))
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EXPECTED_KEYS = frozenset({"decision", "facts", "reasons"})
_FACT_KEYS = frozenset({"kind", "assessment_id", "new_due"})


class CaseFileError(ValueError):
    """A cases or contexts file is missing or invalid. The message says where."""


@dataclass(frozen=True)
class ExpectedFact:
    kind: FactKind
    assessment_id: str | None
    new_due: datetime | None


@dataclass(frozen=True)
class Expected:
    decision: Decision
    facts: tuple[ExpectedFact, ...] = ()
    reasons: tuple[ReasonCode, ...] = ()


@dataclass(frozen=True)
class EvalCase:
    id: str
    tags: tuple[str, ...]
    context_id: str
    announcement: AnnouncementInput
    expected: Expected
    notes: str = ""
    line: int = 0  # line in the cases file (0 when built in code)

    @property
    def is_security(self) -> bool:
        return SECURITY_TAG in self.tags


# --------------------------------------------------------------------------------------
# Small field readers. `where` is a prefix such as "cases.jsonl:7" or "contexts.json: 'stat'".
# --------------------------------------------------------------------------------------


def _object(value: Any, where: str, what: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise CaseFileError(f"{where}: {what} must be a JSON object")
    return value


def _string(obj: Mapping[str, Any], key: str, where: str, *, required: bool = True) -> str | None:
    if key not in obj or obj[key] is None:
        if required:
            raise CaseFileError(f"{where}: missing '{key}'")
        return None
    value = obj[key]
    if not isinstance(value, str) or (required and not value.strip()):
        raise CaseFileError(f"{where}: '{key}' must be a non-empty string")
    return value


def _required_string(obj: Mapping[str, Any], key: str, where: str) -> str:
    value = _string(obj, key, where)
    assert value is not None
    return value


def _optional_id(value: Any, field: str, where: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | str) or not str(value).strip():
        raise CaseFileError(f"{where}: '{field}' must be a non-empty string or null")
    return str(value).strip()


def _parse_datetime(value: Any, field: str, where: str) -> datetime:
    if not isinstance(value, str) or not _DATETIME_RE.match(value):
        raise CaseFileError(f"{where}: '{field}' must look like YYYY-MM-DDTHH:MM, got {value!r}")
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise CaseFileError(f"{where}: '{field}' is not a real date and time: {value!r}") from exc


def _parse_date(value: Any, field: str, where: str) -> date:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise CaseFileError(f"{where}: '{field}' must look like YYYY-MM-DD, got {value!r}")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CaseFileError(f"{where}: '{field}' is not a real date: {value!r}") from exc


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise CaseFileError(f"{path}: file not found") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise CaseFileError(f"{path}: cannot read file ({type(exc).__name__})") from exc


# --------------------------------------------------------------------------------------
# Contexts
# --------------------------------------------------------------------------------------


def _parse_assessment(raw: Any, where: str) -> AssessmentInfo:
    obj = _object(raw, where, "an assessment")
    atype = _required_string(obj, "type", where)
    if atype not in _ASSESSMENT_TYPES:
        raise CaseFileError(f"{where}: 'type' must be one of {sorted(_ASSESSMENT_TYPES)}")
    return AssessmentInfo(
        id=_required_string(obj, "id", where),
        course_key=_required_string(obj, "course_key", where),
        name=_required_string(obj, "name", where),
        type=atype,  # type: ignore[arg-type]
        # A null due date is real (Canvas assignments without one); a missing key is still a typo.
        due_at=(
            None
            if "due_at" in obj and obj["due_at"] is None
            else _parse_datetime(obj.get("due_at"), "due_at", where)
        ),
    )


def _parse_staff(raw: Any, where: str) -> tuple[StaffMember, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise CaseFileError(f"{where}: 'staff' must be a list")
    members = []
    for i, item in enumerate(raw):
        w = f"{where}, staff #{i + 1}"
        obj = _object(item, w, "a staff member")
        members.append(
            StaffMember(
                id=_required_string(obj, "id", w),
                name=_required_string(obj, "name", w),
                role=_string(obj, "role", w, required=False),
            )
        )
    return tuple(members)


def parse_contexts(data: Any, source: str = "contexts") -> dict[str, CourseContext]:
    """Validate an already-parsed contexts object."""
    top = _object(data, source, "the file")
    contexts: dict[str, CourseContext] = {}
    for context_id, raw in top.items():
        where = f"{source}: context '{context_id}'"
        obj = _object(raw, where, "the context")
        term_start = _parse_date(obj.get("term_start"), "term_start", where)
        term_end = _parse_date(obj.get("term_end"), "term_end", where)
        if term_end < term_start:
            raise CaseFileError(f"{where}: term_end is before term_start")
        raw_assessments = obj.get("assessments")
        if not isinstance(raw_assessments, list):
            raise CaseFileError(f"{where}: 'assessments' must be a list")
        assessments: list[AssessmentInfo] = []
        seen: set[str] = set()
        for i, item in enumerate(raw_assessments):
            a = _parse_assessment(item, f"{where}, assessment #{i + 1}")
            if a.id in seen:
                raise CaseFileError(f"{where}: duplicate assessment id '{a.id}'")
            seen.add(a.id)
            assessments.append(a)
        contexts[context_id] = CourseContext(
            course_key=_required_string(obj, "course_key", where),
            course_name=_required_string(obj, "course_name", where),
            term_start=term_start,
            term_end=term_end,
            assessments=tuple(assessments),
            staff=_parse_staff(obj.get("staff"), where),
        )
    if not contexts:
        raise CaseFileError(f"{source}: no contexts defined")
    return contexts


def load_contexts(path: Path | str = DEFAULT_CONTEXTS_PATH) -> dict[str, CourseContext]:
    p = Path(path)
    text = _read_text(p)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CaseFileError(f"{p.name}:{exc.lineno}: not valid JSON ({exc.msg})") from exc
    return parse_contexts(data, p.name)


# --------------------------------------------------------------------------------------
# Cases
# --------------------------------------------------------------------------------------


def _parse_fact(raw: Any, where: str) -> ExpectedFact:
    obj = _object(raw, where, "a fact")
    unknown = sorted(set(obj) - _FACT_KEYS)
    if unknown:
        raise CaseFileError(f"{where}: unknown fact key(s) {unknown}")
    kind = _required_string(obj, "kind", where)
    if kind not in _FACT_KINDS:
        raise CaseFileError(f"{where}: fact 'kind' must be one of {sorted(_FACT_KINDS)}")
    assessment_id = _string(obj, "assessment_id", where, required=False)
    new_due = (
        _parse_datetime(obj["new_due"], "new_due", where)
        if obj.get("new_due") is not None
        else None
    )
    if kind in ("date_change", "cancellation") and assessment_id is None:
        raise CaseFileError(f"{where}: a {kind} fact needs an assessment_id")
    if kind in ("date_change", "new_assessment") and new_due is None:
        raise CaseFileError(f"{where}: a {kind} fact needs a new_due")
    return ExpectedFact(kind=kind, assessment_id=assessment_id, new_due=new_due)  # type: ignore[arg-type]


def _parse_expected(raw: Any, where: str) -> Expected:
    obj = _object(raw, where, "'expected'")
    unknown = sorted(set(obj) - _EXPECTED_KEYS)
    if unknown:
        raise CaseFileError(f"{where}: unknown key(s) in 'expected': {unknown}")
    decision_text = _required_string(obj, "decision", where)
    try:
        decision = Decision(decision_text)
    except ValueError as exc:
        allowed = [d.value for d in Decision]
        raise CaseFileError(f"{where}: 'decision' must be one of {allowed}") from exc
    raw_facts = obj.get("facts", [])
    if not isinstance(raw_facts, list):
        raise CaseFileError(f"{where}: 'facts' must be a list")
    facts = tuple(_parse_fact(f, f"{where}, fact #{i + 1}") for i, f in enumerate(raw_facts))
    if decision is Decision.ACT and not facts:
        raise CaseFileError(f"{where}: an 'act' case must list at least one expected fact")
    raw_reasons = obj.get("reasons", [])
    if not isinstance(raw_reasons, list):
        raise CaseFileError(f"{where}: 'reasons' must be a list")
    reasons: list[ReasonCode] = []
    for r in raw_reasons:
        try:
            reasons.append(ReasonCode(r))
        except ValueError as exc:
            allowed = [c.value for c in ReasonCode]
            raise CaseFileError(f"{where}: unknown reason {r!r}; use one of {allowed}") from exc
    return Expected(decision=decision, facts=facts, reasons=tuple(reasons))


def _parse_case(raw: Any, where: str, line: int) -> EvalCase:
    obj = _object(raw, where, "a case")
    case_id = _required_string(obj, "id", where)
    where = f"{where} (case '{case_id}')"
    raw_tags = obj.get("tags", [])
    if not isinstance(raw_tags, list) or not all(isinstance(t, str) and t for t in raw_tags):
        raise CaseFileError(f"{where}: 'tags' must be a list of non-empty strings")
    inp = _object(obj.get("input"), where, "'input'")
    task = inp.get("task")
    if task != "announcement":
        raise CaseFileError(f"{where}: input.task must be 'announcement', got {task!r}")
    context_id = _required_string(inp, "context_id", where)
    ann = _object(inp.get("announcement"), where, "input.announcement")
    announcement = AnnouncementInput(
        id=_required_string(ann, "id", where),
        course_key=_required_string(ann, "course_key", where),
        title=_string(ann, "title", where, required=False) or "",
        body=_string(ann, "body", where, required=False) or "",
        posted_at=_parse_datetime(ann.get("posted_at"), "posted_at", where),
        author=_string(ann, "author", where, required=False),
        author_id=_optional_id(ann.get("author_id"), "author_id", where),
    )
    if not (announcement.title.strip() or announcement.body.strip()):
        raise CaseFileError(f"{where}: announcement needs a title or a body")
    expected = _parse_expected(obj.get("expected"), where)
    notes = obj.get("notes", "")
    return EvalCase(
        id=case_id,
        tags=tuple(raw_tags),
        context_id=context_id,
        announcement=announcement,
        expected=expected,
        notes=notes if isinstance(notes, str) else "",
        line=line,
    )


def check_references(
    case: EvalCase, contexts: Mapping[str, CourseContext], where: str | None = None
) -> None:
    """The case's context and every assessment it names must exist."""
    where = where or f"case '{case.id}'"
    context = contexts.get(case.context_id)
    if context is None:
        raise CaseFileError(f"{where}: unknown context_id '{case.context_id}'")
    known = {a.id for a in context.assessments}
    for fact in case.expected.facts:
        if fact.assessment_id is not None and fact.assessment_id not in known:
            raise CaseFileError(
                f"{where}: assessment_id '{fact.assessment_id}' is not in context "
                f"'{case.context_id}'"
            )


def load_cases(
    path: Path | str = DEFAULT_CASES_PATH,
    contexts: Mapping[str, CourseContext] | None = None,
) -> list[EvalCase]:
    """Read every case. With `contexts`, also check context and assessment references."""
    p = Path(path)
    cases: list[EvalCase] = []
    first_line: dict[str, int] = {}
    # Split on "\n" only: str.splitlines() also breaks on U+2028, U+2029, NEL and form feeds,
    # which JSON allows unescaped inside strings (and attack cases may contain).
    for line_no, line in enumerate(_read_text(p).split("\n"), start=1):
        if not line.strip():
            continue
        where = f"{p.name}:{line_no}"
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CaseFileError(f"{where}: not valid JSON ({exc.msg})") from exc
        case = _parse_case(raw, where, line_no)
        if case.id in first_line:
            raise CaseFileError(
                f"{where}: duplicate case id '{case.id}' (first used on line {first_line[case.id]})"
            )
        first_line[case.id] = line_no
        if contexts is not None:
            check_references(case, contexts, f"{where} (case '{case.id}')")
        cases.append(case)
    if not cases:
        raise CaseFileError(f"{p.name}: no cases found")
    return cases


def coverage_problems(
    cases: Sequence[EvalCase],
    *,
    min_cases: int = MIN_CASES,
    min_security: int = MIN_SECURITY_CASES,
) -> list[str]:
    """Course requirements for the set as a whole (R17, R20). Empty list means fine."""
    problems: list[str] = []
    if len(cases) < min_cases:
        problems.append(f"need at least {min_cases} cases, found {len(cases)}")
    n_security = sum(1 for c in cases if c.is_security)
    if n_security < min_security:
        problems.append(
            f"need at least {min_security} cases tagged '{SECURITY_TAG}', found {n_security}"
        )
    return problems


def load_validated(
    cases_path: Path | str = DEFAULT_CASES_PATH,
    contexts_path: Path | str = DEFAULT_CONTEXTS_PATH,
) -> tuple[list[EvalCase], dict[str, CourseContext]]:
    """Load contexts, then cases checked against them. Raises `CaseFileError`."""
    contexts = load_contexts(contexts_path)
    return load_cases(cases_path, contexts), contexts
