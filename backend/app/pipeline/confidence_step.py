"""Confidence for one course, from the stored rows (plain code; every number is the engine's).

`compute_course_confidence` reads a course's groups, assessments, submissions and feedback scores
and calls `app.engines.confidence.compute_confidence` (docs/confidence-spec.md). Choices where the
data is thin are stated here, not guessed:

* the target is the course's goal, or the config's default (90) with a Why row saying so;
* "due so far" (signal T) is every counted item whose Canvas due date has passed. A submission after
  the due date is late; no submission at all is missing, which counts as not on time. An item that
  has a score but no submission record (an in-class quiz) and items that take no submission online
  are left out, since there was nothing to be late for;
* class standing (Z) needs a class standard deviation or quartiles. Canvas gives us only the class
  mean, so Z has no data and its weight goes to the grade;
* the stress signal (V) has no source until Study Buddy exists;
* instructor feedback (F) comes from scores the model made earlier and stored on the snapshot's
  `evidence`; `refresh_feedback_work` says which comments still need a model call. Only comments
  by the course's staff count (or, when no staff list is known, comments not by the student);
* the stored class-level score uses the average over all graded work for A (spec open item 4); the
  planner does not recompute a per-assessment A.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ai.feedback import Comment, text_hash
from app.engines.confidence import (
    CONFIG,
    ConfidenceConfig,
    ConfidenceInputs,
    ConfidenceResult,
    FeedbackScore,
    GradedPoint,
    StandingItem,
    blend,
    compute_confidence,
    label_for,
)
from app.engines.grades import MAX_PERCENT
from app.models import ConfidenceSnapshot, Course, User, repo
from app.models.types import utcnow
from app.pipeline.context import CANCELLED
from app.pipeline.grade_inputs import counted, grade_for

NO_ONLINE_SUBMISSION = {"none", "on_paper", "not_graded"}


@dataclass(frozen=True)
class CourseNumbers:
    """What `compute_confidence` was given, for tests and the trace."""

    grade_pct: float | None
    graded_count: int
    graded_weight: float
    on_time_rate: float | None
    avg_hours_early: float | None


@dataclass(frozen=True)
class FeedbackWork:
    """Which instructor comments are already scored and which still need the model."""

    known: tuple[FeedbackScore, ...]  # scored earlier, text unchanged, oldest first
    evidence: tuple[dict[str, Any], ...]  # what is stored: scored and skipped entries
    to_score: tuple[Comment, ...]
    student_names: tuple[str, ...]
    course_code: str


def _percent(score: float, points: float) -> float:
    return score / points * 100.0


def _due_of(a) -> datetime | None:
    return a.canvas_due_at or a.due_at  # the date Canvas judged the submission against


def _graded_weight(course: Course, groups, assessments, score_of) -> float:
    """The fraction of the final grade already graded, 0 to 1.

    A weighted course: each group's weight times the share of its points that are graded. A
    points course: graded points over all points. Ungrouped items carry no weight.
    """
    items = [a for a in counted(assessments) if (a.points_possible or 0) > 0]
    if not items:
        return 0.0

    def graded(a) -> bool:
        return score_of(a) is not None

    if course.apply_assignment_group_weights is False:
        total = sum(a.points_possible for a in items)
        return sum(a.points_possible for a in items if graded(a)) / total if total else 0.0
    by_group: dict[int, list] = {}
    for a in items:
        if a.group_id is not None:
            by_group.setdefault(a.group_id, []).append(a)
    weight_sum = fraction_sum = 0.0
    for g in groups:
        members = by_group.get(g.id, [])
        weight = g.weight_pct or 0.0
        if not members or weight <= 0:
            continue
        points = sum(a.points_possible for a in members)
        done = sum(a.points_possible for a in members if graded(a))
        weight_sum += weight
        fraction_sum += weight * (done / points if points else 0.0)
    return fraction_sum / weight_sum if weight_sum else 0.0


def gather_inputs(
    user_id: int,
    db: Session,
    course: Course,
    now: datetime,
    feedback: Sequence[FeedbackScore] = (),
) -> tuple[ConfidenceInputs, CourseNumbers]:
    assessments = [
        a for a in repo.list_assessments(user_id, db, course.id) if a.status != CANCELLED
    ]
    subs = {
        s.assessment_id: s for s in repo.list_submissions(user_id, db, [a.id for a in assessments])
    }
    groups = repo.list_assignment_groups(user_id, db, course.id)

    def score_of(a) -> float | None:
        sub = subs.get(a.id)
        return None if sub is None else sub.score

    grade = grade_for(course, groups, assessments, score_of)
    # Extra credit can take a course grade past the engine's range; the signals use the capped value
    # (the grade shown to the student is not capped here).
    grade_pct = min(grade.percent, MAX_PERCENT) if grade.has_grade else None

    graded = []  # (when, percent, standing item) for each counted, scored item
    for a in counted(assessments):
        sub = subs.get(a.id)
        points = a.points_possible or 0.0
        if sub is None or sub.score is None or points <= 0:
            continue
        pct = _percent(sub.score, points)
        if pct > MAX_PERCENT:  # extra credit past the engine's range is left out of the signals
            continue
        when = sub.graded_at or sub.submitted_at or _due_of(a)
        mean_pct = None if sub.class_mean is None else _percent(sub.class_mean, points)
        graded.append((when, pct, StandingItem(score_pct=pct, mean_pct=mean_pct)))
    graded.sort(key=lambda g: (g[0] is None, g[0] or now))
    points_list = tuple(GradedPoint(g[0], g[1]) for g in graded if g[0] is not None)
    score_pcts = tuple(g[1] for g in graded)

    flags: list[bool] = []
    hours: list[float] = []
    for a in counted(assessments):
        due = _due_of(a)
        sub = subs.get(a.id)
        if sub is not None and sub.submitted_at is not None and due is not None:
            flags.append(sub.submitted_at <= due)
            hours.append((due - sub.submitted_at).total_seconds() / 3600.0)
            continue
        if due is None or due > now:
            continue
        types = {str(t) for t in (a.submission_types or [])}
        if types and types <= NO_ONLINE_SUBMISSION:
            continue
        if sub is not None and sub.score is not None:
            continue  # graded with no submission record (for example in class)
        flags.append(False)  # due, nothing submitted: missing counts as not on time

    weight = _graded_weight(course, groups, assessments, score_of)
    inputs = ConfidenceInputs(
        grade_pct=grade_pct,
        target_pct=course.goal_pct if course.goal_pct and 0 < course.goal_pct <= 100 else None,
        graded_count=len(graded),
        graded_weight=weight,
        points=points_list,
        score_pcts=score_pcts,
        standing=tuple(g[2] for g in graded),
        on_time=tuple(flags),
        hours_before_due=tuple(hours),
        feedback=tuple(feedback),
    )
    numbers = CourseNumbers(
        grade_pct=grade_pct,
        graded_count=len(graded),
        graded_weight=weight,
        on_time_rate=(sum(flags) / len(flags)) if flags else None,
        avg_hours_early=(sum(hours) / len(hours)) if hours else None,
    )
    return inputs, numbers


# --- instructor feedback ----------------------------------------------------------------------


def _instructor_comments(user: User, db: Session, course: Course) -> list[tuple[int, str]]:
    """(comment id, text) of the comments written by the course's staff, oldest first."""
    assessments = repo.list_assessments(user.id, db, course.id)
    sub_ids = [s.id for s in repo.list_submissions(user.id, db, [a.id for a in assessments])]
    if not sub_ids:
        return []
    staff = {s.name.strip().casefold() for s in repo.list_course_staff(user.id, db, course.id)}
    if not staff:
        # Canvas comments carry only a display name. Without the course's staff list there is no
        # way to tell an instructor from a classmate (a peer reviewer) or from the student, so
        # nothing is scored: F is missing and its weight goes to the other signals.
        return []
    out = []
    for c in repo.list_feedback(user.id, db, sub_ids):
        author = (c.author or "").strip().casefold()
        if author in staff and c.text and c.text.strip():
            out.append((c.id, c.text))
    return out


def refresh_feedback_work(user_id: int, db: Session, course: Course) -> FeedbackWork:
    """Split the course's instructor comments into already-scored and still-to-score.

    A comment is scored once. It is scored again only if its text changed (its hash differs).
    """
    user = db.get(User, user_id)
    if user is None:
        return FeedbackWork((), (), (), (), course.code)
    latest = repo.latest_confidence(user_id, db, course.id)
    stored = {
        e["comment_id"]: e
        for e in (latest.evidence or [] if latest is not None else [])
        if isinstance(e, dict) and "comment_id" in e
    }
    known: list[FeedbackScore] = []
    evidence: list[dict[str, Any]] = []
    todo: list[Comment] = []
    for cid, text in _instructor_comments(user, db, course):
        key = f"c{cid}"
        digest = text_hash(text)
        entry = stored.get(key)
        if entry is not None and entry.get("text_hash") == digest:
            evidence.append(entry)
            if "strength" in entry:
                known.append(
                    FeedbackScore(
                        strength=float(entry["strength"]),
                        quote=str(entry.get("quote", "")),
                        themes=tuple(entry.get("themes") or ()),
                        comment_id=key,
                    )
                )
        else:
            todo.append(Comment(key, text))
    return FeedbackWork(tuple(known), tuple(evidence), tuple(todo), (user.name or "",), course.code)


def merge_feedback(
    work: FeedbackWork, scores: Mapping[str, FeedbackScore], skipped: Mapping[str, str]
) -> tuple[tuple[FeedbackScore, ...], tuple[dict[str, Any], ...]]:
    """The scores to use (oldest comment first) and the evidence to store, after a model call."""
    by_id = {c.id: c for c in work.to_score}
    evidence = list(work.evidence)
    new_scores: list[FeedbackScore] = []
    for cid, comment in by_id.items():
        digest = text_hash(comment.text)
        if cid in scores:
            s = scores[cid]
            new_scores.append(s)
            evidence.append(
                {
                    "comment_id": cid,
                    "text_hash": digest,
                    "strength": s.strength,
                    "quote": s.quote,
                    "themes": list(s.themes),
                }
            )
        elif cid in skipped:
            evidence.append({"comment_id": cid, "text_hash": digest, "skipped": skipped[cid]})
    everything = sorted([*work.known, *new_scores], key=lambda s: int(s.comment_id[1:] or 0))
    evidence.sort(key=lambda e: int(str(e["comment_id"])[1:] or 0))
    return tuple(everything), tuple(evidence)


# --- the computation ----------------------------------------------------------------------------


def _raw_for(user_id: int, db: Session, course: Course, now: datetime) -> float | None:
    """The score before shrinkage, using feedback already stored (no model call)."""
    work = refresh_feedback_work(user_id, db, course)
    inputs, _ = gather_inputs(user_id, db, course, now, work.known)
    return compute_confidence(inputs).raw


def other_raw_values(user_id: int, db: Session, course: Course, now: datetime) -> list[float]:
    """Raw scores of the student's other classes that have graded work (for shrinkage)."""
    out = []
    for other in repo.list_courses(user_id, db):
        if other.id == course.id:
            continue
        raw = _raw_for(user_id, db, other, now)
        if raw is not None:
            out.append(raw)
    return out


def compute_course_confidence(
    user_id: int,
    db: Session,
    course: Course,
    *,
    now: datetime | None = None,
    feedback: Sequence[FeedbackScore] | None = None,
    evidence: Sequence[Mapping[str, Any]] | None = None,
    others: Sequence[float] | None = None,
    cfg: ConfidenceConfig | None = None,
) -> tuple[ConfidenceResult, CourseNumbers]:
    """The confidence of one class. Never None: a class with no goal uses the default target and
    a class with nothing graded uses the shrinkage target (spec R1, R13)."""
    moment = now or utcnow()
    if feedback is None:
        work = refresh_feedback_work(user_id, db, course)
        feedback, evidence = work.known, work.evidence
    inputs, numbers = gather_inputs(user_id, db, course, moment, feedback)
    previous = repo.latest_confidence(user_id, db, course.id)
    result = compute_confidence(
        inputs,
        cfg=cfg,
        student_value=None if previous is None else previous.student_value,
        previous=None if previous is None else previous.runway_value,
        other_confs=other_raw_values(user_id, db, course, moment) if others is None else others,
        evidence=evidence or (),
    )
    return result, numbers


# --- snapshots ----------------------------------------------------------------------------------


def snapshot_rows(result: ConfidenceResult) -> list[dict]:
    return [
        {"dir": r.dir, "text": r.text, "source": r.source, "delta": r.delta} for r in result.why
    ]


def signals_json(result: ConfidenceResult) -> dict[str, Any]:
    """Everything needed to reproduce and explain a score (spec R16)."""
    return {
        "values": {k: result.signals.get(k) for k in sorted(result.signals)},
        "weights_used": dict(result.weights_used),
        "dropped": list(result.dropped),
        "raw": result.raw,
        "shrink": {
            "lambda": result.shrink_lambda,
            "target": result.shrink_target,
            "graded_weight": result.graded_weight,
        },
        "target_pct": result.target_pct,
        "target_defaulted": result.target_defaulted,
        "rules": list(result.rules_applied),
    }


def save_snapshot(
    user_id: int,
    db: Session,
    course: Course,
    result: ConfidenceResult,
    now: datetime,
    *,
    sync_id: int | None = None,
) -> ConfidenceSnapshot | None:
    """Add a snapshot unless the latest one already says the same (a repeated sync adds none).

    Snapshots are append-only: nothing here, and nothing in the slider, edits an older row.
    """
    previous = repo.latest_confidence(user_id, db, course.id)
    reasons = snapshot_rows(result)
    signals = signals_json(result)
    evidence = [dict(e) for e in result.evidence]
    if (
        previous is not None
        and previous.value == result.effective
        and previous.label == result.effective_label
        and previous.runway_value == result.value
        and previous.student_value == result.student
        and previous.reasons == reasons
        and previous.signals == signals
        and (previous.evidence or []) == evidence
        and previous.config_version == result.config_version
    ):
        return None
    row = ConfidenceSnapshot(
        user_id=user_id,
        course_id=course.id,
        value=result.effective,
        label=result.effective_label,
        runway_value=result.value,
        student_value=result.student,
        reasons=reasons,
        created_at=now,
        config_version=result.config_version,
        sync_id=sync_id,
        signals=signals,
        evidence=evidence,
    )
    db.add(row)
    db.flush()
    return row


def record_student_value(
    user_id: int, db: Session, course: Course, student: float, now: datetime | None = None
) -> ConfidenceSnapshot | None:
    """The student moved the slider: add a snapshot with their value and the new blend.

    A new row copies the newest one (its signals, reasons and evidence), so the history keeps every
    value Runway and the student had. Returns None when there is no snapshot to copy, and the
    newest row itself when it already holds this value.
    """
    latest = repo.latest_confidence(user_id, db, course.id)
    if latest is None:
        return None
    if latest.student_value == student:
        return latest
    mixed = blend(latest.runway_value, student)
    row = ConfidenceSnapshot(
        user_id=user_id,
        course_id=course.id,
        value=mixed,
        label=label_for(mixed),
        runway_value=latest.runway_value,
        student_value=student,
        reasons=list(latest.reasons or []),
        created_at=now or utcnow(),
        config_version=latest.config_version or CONFIG.version,
        sync_id=None,
        signals=latest.signals,
        evidence=latest.evidence,
    )
    db.add(row)
    db.flush()
    return row
