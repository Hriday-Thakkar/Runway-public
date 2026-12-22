"""What happens to a stored sync: announcements read, facts and cards written, plan re-made (S1).

One call, `run_sync`, per sync. Order of work and why:

1. Grades first: new grades give a new confidence snapshot per course, so the plan below is made
   with the labels the student now has.
2. A baseline plan if the student has none, so every change has something to undo back to.
3. Each new announcement, oldest first (an old move must land before a later one reads its date):

   A. no transaction: load a snapshot of the course, call `process_announcement` (a model call).
   B. one transaction: claim the announcement, apply the verified change, write the fact, the card
      and the trace row. The claim is `UPDATE ... WHERE state = 'new'`, so two workers (or a retry)
      cannot both act on one announcement.
   C. no transaction: the planning agent re-plans (up to 10 model calls). Its store commits the
      new plan version on its own, atomically, as a compare-and-set.
   D. one short transaction: fill the card's plan numbers and explanation, finish the trace.

   If C fails or loses a race, the date change stands, the card says the plan did not change, and
   nothing is half written.

A model outage leaves the announcement `new`: every run picks up all `new` announcements, so the
next sync retries it. The job never raises: an unexpected error marks the sync `failed` and logs
the exception type only (no announcement text, ever).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.agents.loop import Gateway, run_planning_agent
from app.agents.types import AgentResult, ChangeNotice, RunContext
from app.ai.announcements import process_announcement
from app.ai.contracts import Decision, FactProposal, Outcome, ReasonCode
from app.ai.feedback import score_comments
from app.ai.llm import ErrorKind, LLMError
from app.ai.syllabus import extract_syllabus
from app.ai.verifier import verify_extraction
from app.engines.confidence import CONFIG, compute_confidence, critical_gap_level, should_make_card
from app.engines.plandiff import diff
from app.models import (
    AgentRun,
    AgentStep,
    Announcement,
    Assessment,
    Change,
    Course,
    DecisionCard,
    Fact,
    Submission,
    Sync,
    User,
    repo,
)
from app.pipeline import cards, syllabus_step
from app.pipeline.confidence_step import (
    compute_course_confidence,
    gather_inputs,
    merge_feedback,
    refresh_feedback_work,
    save_snapshot,
)
from app.pipeline.context import CANCELLED, announcement_input, course_context
from app.pipeline.recorder import RecordingGateway
from app.pipeline.store import (
    DbAgentStore,
    ensure_baseline,
    replan_for_confidence_change,
    replan_for_new_items,
)
from app.pipeline.timeutil import from_naive_local, to_local, to_naive_local, zone_for

logger = logging.getLogger("runway.pipeline")

MAX_ANNOUNCEMENTS_PER_RUN = 100  # the rest stay `new` and are read at the next sync
# Stop starting new announcements after this many seconds, so the job ends well inside the queue's
# 900 s timeout (each act can run the planning agent: several model calls, about 20 s each on
# gemini-3.8-flash). The rest stay `new` and are read at the next sync.
JOB_BUDGET_S = 600.0
ASK_FIRST = "ask_first"

STATUS_PROCESSING = "processing"
STATUS_DONE = "done"
STATUS_FAILED = "failed"


def _monotonic() -> float:
    """The job's stopwatch (a function, so a test can replace it)."""
    return time.monotonic()


# --- the trace ------------------------------------------------------------------------------------


@dataclass
class Trace:
    """Rows for `agent_steps`: kind, name and short summaries made only of sizes, hashes, ids and
    reason codes. No prompt, announcement or model text."""

    rows: list[tuple[str, str, str, str]] = field(default_factory=list)

    def add(self, kind: str, name: str, input_summary: str, output_summary: str) -> None:
        self.rows.append((kind, name, input_summary[:500], output_summary[:500]))


class SyncLog:
    """`syncs.log`: lines the Connect screen shows. Generic wording, no Canvas text."""

    def __init__(self, engine: Engine, user_id: int, sync_id: int) -> None:
        self._engine, self._user_id, self._sync_id = engine, user_id, sync_id

    def add(self, text: str, *, done: bool = True) -> None:
        with Session(self._engine) as db, db.begin():
            sync = repo.get_owned(self._user_id, db, Sync, self._sync_id)
            if sync is not None:
                sync.log = [*(sync.log or []), {"text": text, "done": done}]

    def status(self, status: str) -> None:
        with Session(self._engine) as db, db.begin():
            sync = repo.get_owned(self._user_id, db, Sync, self._sync_id)
            if sync is not None:
                sync.status = status


@dataclass
class Job:
    engine: Engine
    gateway: Gateway
    user_id: int
    zone: ZoneInfo
    autonomy: str
    now: datetime  # aware, the only clock this run uses
    log: SyncLog
    clock: Callable[[], float] = field(default=time.monotonic, repr=False)
    started: float = field(default=0.0, repr=False)
    confidence_moved: bool = False  # a saved class's planning confidence changed this sync

    @property
    def local_now(self) -> datetime:
        return to_local(self.now, self.zone)


# --- entry point ----------------------------------------------------------------------------------


def run_sync(sync_id: int, *, engine: Engine, gateway: Gateway, now: datetime) -> None:
    """Process one sync. Never raises."""
    try:
        with Session(engine) as db:
            user_id = repo.sync_owner(db, sync_id)  # the one lookup without a user id
            if user_id is None:
                return
            sync = repo.get_owned(user_id, db, Sync, sync_id)
            user = db.get(User, user_id)
            if sync is None or user is None or sync.status == STATUS_DONE:
                return  # gone, or already done: a second run changes nothing
            zone, autonomy = zone_for(user.timezone), user.autonomy
            changes = repo.list_changes(user_id, db, sync_id)
            change_for_announcement = {
                c.entity_id: c.id for c in changes if c.kind == "announcement"
            }
            grade_changes = [c for c in changes if c.kind == "grade_posted"]
            new_files = sum(1 for c in changes if c.kind == "new_file")
            grade_course_ids = _courses_of_grades(user_id, db, grade_changes)
            moved = [c for c in changes if c.kind == "due_moved"]
            moved_course_ids = _courses_of_moves(user_id, db, moved)
    except Exception as exc:  # noqa: BLE001 - see the module docstring
        logger.error("process_sync %s: could not start (%s)", sync_id, type(exc).__name__)
        return

    log = SyncLog(engine, user_id, sync_id)
    job = Job(engine, gateway, user_id, zone, autonomy, now, log, clock=_monotonic)
    job.started = job.clock()
    try:
        log.status(STATUS_PROCESSING)
        label_changes = _update_confidence(job, sync_id, set(grade_course_ids))
        ensure_baseline(engine, user_id, now=now)
        if moved:
            _replan_for_due_moves(job, moved_course_ids)
        summary = _read_announcements(job, change_for_announcement)
        syllabus_lines = _read_syllabi(job)
        for course_id, old_label, new_label, title in label_changes:
            _replan_for_confidence(job, course_id, old_label, new_label, title)
        if job.confidence_moved:
            _replan_quietly(job)  # a move inside a label has no card, but the plan follows it
        _replan_for_new_items(job)  # an exam or quiz a later sync brought in gets study blocks
        if new_files:
            log.add(f"{new_files} new file{'s' if new_files != 1 else ''} noted")
        for line in [*syllabus_lines, *summary.lines()]:
            log.add(line)
        log.status(STATUS_DONE)
    except Exception as exc:  # noqa: BLE001
        logger.error("process_sync %s failed (%s)", sync_id, type(exc).__name__)
        try:
            log.add("Something went wrong while reading your classes. It will retry.", done=False)
            log.status(STATUS_FAILED)
        except Exception:  # noqa: BLE001 - the database itself may be down
            logger.error("process_sync %s: could not record the failure", sync_id)


@dataclass
class Summary:
    acted: int = 0
    asked: int = 0
    held: int = 0
    ignored: int = 0
    unavailable: int = 0
    failed: int = 0
    deferred: int = 0

    def lines(self) -> list[str]:
        def n(count: int, word: str) -> str:
            return f"{count} {word}" + ("" if count == 1 else "s")

        out = []
        if self.acted:
            out.append(f"{n(self.acted, 'announcement')} changed your plan")
        if self.asked:
            out.append(f"{n(self.asked, 'question')} for you")
        if self.held:
            out.append(f"{n(self.held, 'announcement')} held for review")
        if self.unavailable:
            out.append(
                f"AI is unavailable: {n(self.unavailable, 'announcement')} "
                "will be read at the next sync"
            )
        if self.failed:
            out.append(f"{n(self.failed, 'announcement')} could not be read and will retry")
        if self.deferred:
            out.append(f"{n(self.deferred, 'older announcement')} left for the next sync")
        return out


# --- grades and confidence ------------------------------------------------------------------------


def _courses_of_grades(user_id: int, db: Session, grade_changes: list[Change]) -> list[int]:
    """Courses with a new grade in this sync (by submission or assessment id), in id order."""
    course_ids: set[int] = set()
    for change in grade_changes:
        assessment_id = None
        if change.entity_type == "submission":
            sub = repo.get_owned(user_id, db, Submission, change.entity_id)
            assessment_id = None if sub is None else sub.assessment_id
        elif change.entity_type == "assessment":
            assessment_id = change.entity_id
        assessment = (
            None
            if assessment_id is None
            else repo.get_owned(user_id, db, Assessment, assessment_id)
        )
        if assessment is not None:
            course_ids.add(assessment.course_id)
    return sorted(course_ids)


def _update_confidence(
    job: Job, sync_id: int, grade_course_ids: set[int]
) -> list[tuple[int, str, str, str]]:
    """Recompute every class after a sync (docs/confidence-spec.md R1, R27).

    Three steps, so no database transaction is open while the model works: (1) read which
    instructor comments still need a score, (2) ask the model for those (signal F), (3) compute all
    classes, shrink each against the others, save append-only snapshots. A model that is down just
    means no new feedback scores. Returns (course id, old label, new label, card title) for every
    class whose label changed or whose score dropped by 0.10 or more (R29).
    """
    with Session(job.engine) as db:
        courses = repo.list_courses(job.user_id, db)
        work = {c.id: refresh_feedback_work(job.user_id, db, c) for c in courses}
    scored = {}
    for course_id, w in work.items():
        if not w.to_score:
            continue
        try:
            outcome = score_comments(
                job.gateway, w.to_score, student_names=w.student_names, course_code=w.course_code
            )
        except LLMError:
            continue  # the model is unavailable: keep the scores we already have
        scored[course_id] = merge_feedback(w, outcome.scores, outcome.skipped)

    changed: list[tuple[int, str, str, str]] = []
    with Session(job.engine) as db, db.begin():
        courses = repo.list_courses(job.user_id, db)
        use = {
            c.id: scored.get(c.id) or (work[c.id].known, work[c.id].evidence)
            for c in courses
            if c.id in work
        }
        raw: dict[int, float | None] = {}
        for c in courses:
            if c.id not in use:
                continue
            try:
                inputs, _ = gather_inputs(job.user_id, db, c, job.now, use[c.id][0])
                raw[c.id] = compute_confidence(inputs).raw
            except Exception as exc:  # noqa: BLE001 - one class must not stop the sync
                logger.error("confidence for course %s failed (%s)", c.id, type(exc).__name__)
        for c in courses:
            if c.id not in use or c.id not in raw:
                continue
            others = [v for k, v in raw.items() if k != c.id and v is not None]
            try:
                result, numbers = compute_course_confidence(
                    job.user_id,
                    db,
                    c,
                    now=job.now,
                    feedback=use[c.id][0],
                    evidence=use[c.id][1],
                    others=others,
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("confidence for course %s failed (%s)", c.id, type(exc).__name__)
                continue
            before = repo.latest_confidence(job.user_id, db, c.id)
            row = save_snapshot(job.user_id, db, c, result, job.now, sync_id=sync_id)
            if row is None:
                continue
            if before is None or abs(row.value - before.value) > 1e-9:
                # A class's first number counts as a move: a plan made before it existed used the
                # label table, so its lead times must be redone with the number (R25).
                job.confidence_moved = True
            if before is None:
                continue
            # No card for a class with nothing graded yet (its number is only the other classes'),
            # nor against a snapshot made under other thresholds (the first sync after the
            # thresholds change would otherwise announce a label change nothing caused).
            comparable = numbers.graded_count > 0 and before.config_version == CONFIG.version
            if comparable and should_make_card(before.label, row.label, before.value, row.value):
                title = (
                    f"{c.code} is now {row.label}"
                    if before.label != row.label
                    else f"{c.code} slipped, and is still {row.label}"
                )
                changed.append((c.id, before.label, row.label, title))
            if c.id in grade_course_ids:
                _critical_gap_card(job, db, c, before, row)
    return changed


GAP_NOTES = {
    1: (
        "A note about {code}",
        "You rated {code} higher than Runway does. It may be worth a look at your recent grades.",
    ),
    2: (
        "{code}: your rating is well above Runway's",
        "Your rating for {code} is still well above what your grades support. Planning uses "
        "the middle, so your prep starts later than Runway would choose.",
    ),
    3: (
        "A closer look at {code}",
        "Your rating for {code} has kept moving away from your grades. Open the class page to "
        "see what Runway sees and decide whether to lower it.",
    ),
}


def _read_syllabi(job: Job) -> list[str]:
    """Read each class's changed syllabus (plan task A5)."""
    return read_syllabi(job.engine, job.gateway, job.user_id, job.now, job.zone)


def read_syllabi(
    engine: Engine,
    gateway: Gateway,
    user_id: int,
    now: datetime,
    zone: ZoneInfo,
    course_id: int | None = None,
) -> list[str]:
    """Read changed syllabi (one class's when `course_id` is given). Never raises for one class.

    Read, ask the model with no transaction open, then store. A model that is down leaves the
    class's hash alone, so the next sync tries again."""
    try:
        with Session(engine) as db:
            work = syllabus_step.plan_reads(user_id, db, course_id)
    except Exception as exc:  # noqa: BLE001 - one step must not stop the sync
        logger.error("syllabus read could not start (%s)", type(exc).__name__)
        return []
    done: list[tuple[syllabus_step.SyllabusWork, object]] = []
    unavailable: list[syllabus_step.SyllabusWork] = []
    for item in work:
        try:
            done.append(
                (item, extract_syllabus(gateway, item.sources, item.term_start, item.term_end))
            )
        except LLMError:
            unavailable.append(item)  # try again after a wait, not at every 15-minute check
        except Exception as exc:  # noqa: BLE001
            logger.error("syllabus read failed (%s)", type(exc).__name__)
            unavailable.append(item)  # an unexpected error is not retried at every sync either
    lines: list[str] = []
    if unavailable:
        with Session(engine) as db, db.begin():
            for item in unavailable:
                syllabus_step.mark_tried(user_id, db, item.course_id, item.digest, now)
    if not done:
        return lines
    with Session(engine) as db, db.begin():
        for item, result in done:
            line = syllabus_step.store_result(
                user_id,
                db,
                item,
                result,
                now,
                local_date=lambda a: to_local(a.canvas_due_at, zone).date(),
            )
            if line:
                lines.append(line)
    return lines


def _replan_quietly(job: Job) -> None:
    """Re-plan with the planning confidences just saved, with no card and no model call.

    Lead time follows the confidence continuously (R23), so a grade can move a class's prep start
    without changing its label; only a label change or a 0.10 drop gets a card (R29), but the plan
    must still follow the number (R25, R27). A new version is saved only if the plan changed.
    """
    try:
        with Session(job.engine) as db, db.begin():
            replan_for_confidence_change(
                db, job.user_id, now=job.now, reason="Your grades moved your confidence"
            )
    except Exception as exc:  # noqa: BLE001 - one step must not stop the sync
        logger.error("quiet re-plan failed (%s)", type(exc).__name__)


def _replan_for_new_items(job: Job) -> None:
    """Give an item that is missing from the saved plan its study blocks, with no card and no model
    call. A new version is saved only if the plan changed."""
    try:
        with Session(job.engine) as db, db.begin():
            replan_for_new_items(db, job.user_id, now=job.now, reason="New items from Canvas")
    except Exception as exc:  # noqa: BLE001 - one step must not stop the sync
        logger.error("re-plan for new items failed (%s)", type(exc).__name__)


def _critical_gap_card(job: Job, db: Session, course: Course, before, row) -> None:
    """A suggestion when the student rates a class well above Runway and the gap widens (R20).

    At most one per new-grade event; three escalating levels, counted from the earlier cards.
    """
    if row.student_value is None:
        return
    prev_gap = None if before.student_value is None else before.student_value - before.runway_value
    earlier = len(
        db.scalars(
            select(DecisionCard.id).where(
                DecisionCard.user_id == job.user_id,
                DecisionCard.course_id == course.id,
                DecisionCard.source_ref.like("critical_gap:%"),
            )
        ).all()
    )
    level = critical_gap_level(row.student_value, row.runway_value, prev_gap, earlier)
    if level == 0:
        return
    title, body = GAP_NOTES[level]
    db.add(
        DecisionCard(
            user_id=job.user_id,
            kind="update",
            state="applied",
            course_id=course.id,
            title=title.format(code=course.code),
            changed=body.format(code=course.code),
            explanation_state="basic",
            source_ref=f"critical_gap:{level}",
            created_at=job.now,
        )
    )


def _replan_for_confidence(
    job: Job, course_id: int, old_label: str, new_label: str, title: str | None = None
) -> None:
    """The label changed, so lead times change: re-plan and say so in an `update` card."""
    with Session(job.engine) as db, db.begin():
        course = repo.get_owned(job.user_id, db, Course, course_id)
        current = repo.current_plan_version(job.user_id, db)
        if course is None or current is None:
            return
        run = AgentRun(user_id=job.user_id, trigger="sync", started_at=job.now)
        db.add(run)
        db.flush()
        run_id, code, key, plan_from = run.id, course.code, str(course.id), current.version_no
    notice = ChangeNotice(kind="confidence_change", course_id=key)
    result = _run_agent(job, run_id, notice)
    steps = Trace()
    steps.add("tool", "confidence_changed", f"course {course_id}", f"{old_label} -> {new_label}")
    with Session(job.engine) as db, db.begin():
        card = DecisionCard(
            user_id=job.user_id,
            kind="update",
            state="applied",
            course_id=course_id,
            title=title or f"{code} is now {new_label}",
            explanation_state="basic",
            created_at=job.now,
            plan_from=plan_from,
        )
        db.add(card)
        db.flush()
        _finish(job, db, run_id, steps, result, [card], "confidence")


def _courses_of_moves(user_id: int, db: Session, moved: list[Change]) -> list[int]:
    """Courses of the assessments whose Canvas due date moved (by assessment id), in id order."""
    course_ids: set[int] = set()
    for change in moved:
        if change.entity_type != "assessment":
            continue
        assessment = repo.get_owned(user_id, db, Assessment, change.entity_id)
        if assessment is not None:
            course_ids.add(assessment.course_id)
    return sorted(course_ids)


def _replan_for_due_moves(job: Job, course_ids: list[int]) -> None:
    """Canvas moved a due date (ingest already stored it): re-plan once, and say so in an `update`
    card per course if the plan changed. The planner reads the database, so the exact dates are not
    needed here."""
    with Session(job.engine) as db, db.begin():
        current = repo.current_plan_version(job.user_id, db)
        if current is None:
            return
        run = AgentRun(user_id=job.user_id, trigger="sync", started_at=job.now)
        db.add(run)
        db.flush()
        run_id, plan_from = run.id, current.version_no
    only = str(course_ids[0]) if len(course_ids) == 1 else None
    result = _run_agent(job, run_id, ChangeNotice(kind="other", course_id=only))
    steps = Trace()
    steps.add(
        "tool", "canvas_due_moved", "ingest reported a moved due date", "re-plan from stored dates"
    )
    with Session(job.engine) as db, db.begin():
        rows: list[DecisionCard] = []
        if result is not None and result.plan_to is not None:
            targets = [repo.get_owned(job.user_id, db, Course, cid) for cid in course_ids]
            for course in [c for c in targets if c is not None] or [None]:
                title = (
                    "A due date changed in Canvas"
                    if course is None
                    else f"{course.code}: a due date changed in Canvas"
                )
                card = DecisionCard(
                    user_id=job.user_id,
                    kind="update",
                    state="applied",
                    course_id=None if course is None else course.id,
                    title=title,
                    explanation_state="basic",
                    created_at=job.now,
                    plan_from=plan_from,
                )
                db.add(card)
                rows.append(card)
            db.flush()
        _finish(job, db, run_id, steps, result, rows, "due_moved")


# --- announcements --------------------------------------------------------------------------------


def _read_announcements(job: Job, change_for_announcement: dict[int, int]) -> Summary:
    summary = Summary()
    with Session(job.engine) as db:
        ids = [a.id for a in repo.list_announcements(job.user_id, db, state="new")]
    if len(ids) > MAX_ANNOUNCEMENTS_PER_RUN:
        summary.deferred = len(ids) - MAX_ANNOUNCEMENTS_PER_RUN
        ids = ids[:MAX_ANNOUNCEMENTS_PER_RUN]
    for position, announcement_id in enumerate(ids):
        if job.clock() - job.started > JOB_BUDGET_S:
            summary.deferred += len(ids) - position
            break
        change_id = change_for_announcement.get(announcement_id)
        try:
            outcome = _handle(job, announcement_id, change_id)
        except Exception as exc:  # noqa: BLE001 - one bad announcement must not stop the rest
            logger.error("announcement %s failed (%s)", announcement_id, type(exc).__name__)
            outcome = _hold_unreadable(job, announcement_id, change_id, type(exc).__name__)
        if outcome == "act":
            summary.acted += 1
        elif outcome == "ask":
            summary.asked += 1
        elif outcome == "hold":
            summary.held += 1
        elif outcome == "unavailable":
            summary.unavailable += 1
        elif outcome == "failed":
            summary.failed += 1
        else:
            summary.ignored += 1
    return summary


def _hold_unreadable(job: Job, announcement_id: int, change_id: int | None, error: str) -> str:
    """Something broke while handling this announcement. Hold it (a held card, nothing applied) so
    it does not fail the same way at the head of every later sync. If it was already claimed (the
    failure came after its change was written) leave it alone. If even this write fails (the
    database is down) it stays `new` and the next sync tries again."""
    try:
        with Session(job.engine) as db, db.begin():
            claimed = db.execute(
                update(Announcement)
                .where(
                    Announcement.id == announcement_id,
                    Announcement.user_id == job.user_id,
                    Announcement.state == "new",
                )
                .values(state="held")
            ).rowcount
            if claimed != 1:
                return "skipped"
            ann = repo.get_owned(job.user_id, db, Announcement, announcement_id)
            course = repo.get_owned(job.user_id, db, Course, ann.course_id) if ann else None
            if ann is None or course is None:
                return "skipped"
            run = AgentRun(
                user_id=job.user_id, trigger="sync", started_at=job.now, finished_at=job.now
            )
            run.result = "held:error"
            db.add(run)
            db.flush()
            trace = Trace()
            trace.add("tool", "pipeline_error", f"announcement {announcement_id}", error)
            _write_steps(db, job.user_id, run.id, trace, offset=0)
            writer = _Writer(job, db, ann, course, change_id, None)
            writer.hold(_UNREADABLE)
        return "hold"
    except Exception as exc:  # noqa: BLE001
        logger.error("announcement %s: could not hold it (%s)", announcement_id, type(exc).__name__)
        return "failed"


@dataclass
class Applied:
    """What step B wrote, for steps C and D."""

    run_id: int
    cards: list[int]
    notice: ChangeNotice | None  # set when the plan should be re-made
    plan_from: int | None
    decision: str


def _handle(job: Job, announcement_id: int, change_id: int | None) -> str:
    """One announcement through steps A to D. Returns act, ask, hold, ignore, unavailable or
    skipped (claimed by someone else, gone, or stale)."""
    # A. snapshot, no transaction held while the model works
    with Session(job.engine) as db:
        ann = repo.get_owned(job.user_id, db, Announcement, announcement_id)
        if ann is None or ann.state != "new":
            return "skipped"
        course = repo.get_owned(job.user_id, db, Course, ann.course_id)
        if course is None:
            return "skipped"
        assessments = repo.list_assessments(job.user_id, db, course.id)
        data = announcement_input(ann, course, job.zone)
        context = course_context(course, assessments, data, job.zone)
        course_code = course.code
    recorder = RecordingGateway(job.gateway)  # type: ignore[arg-type]
    trace = Trace()
    try:
        outcome = process_announcement(recorder, data, context)
    except LLMError as exc:
        trace.add(
            "model",
            "announcement_extract",
            f"announcement {announcement_id}",
            f"error: {exc.kind.value}",
        )
        if exc.kind is not ErrorKind.BLOCKED:
            _record_unavailable(job, trace, exc.kind)
            return "unavailable"
        # The provider refused to read this text (a filter, often because it is hostile). Asking
        # again would get the same refusal for ever, so hold it like any answer we cannot use.
        outcome = verify_extraction(None, data, context)  # type: ignore[arg-type]
    _trace_extraction(trace, announcement_id, recorder, outcome)

    # B. one transaction
    try:
        applied = _apply(job, announcement_id, change_id, course_code, outcome, trace, recorder)
    except _Stale:
        return "skipped"
    if applied is None:
        return "skipped"

    # C. the planning agent, no transaction held
    result = None
    if applied.notice is not None:
        result = _run_agent(job, applied.run_id, applied.notice)

    # D. one short transaction
    with Session(job.engine) as db, db.begin():
        cards_ = [db.get(DecisionCard, cid) for cid in applied.cards]
        _finish(
            job,
            db,
            applied.run_id,
            trace,
            result,
            [c for c in cards_ if c is not None],
            applied.decision,
            tokens=(recorder.input_tokens, recorder.output_tokens, recorder.latency_ms),
        )
    return applied.decision


class _Stale(Exception):
    """The assessment changed between reading and writing: leave the announcement `new`."""


_UNREADABLE = Outcome(decision=Decision.HOLD, reasons=(ReasonCode.MALFORMED_EXTRACTION,))


def _trace_extraction(
    trace: Trace, announcement_id: int, recorder: RecordingGateway, outcome: Outcome
) -> None:
    if recorder.records:
        rec = recorder.records[0]
        trace.add(
            "model",
            "announcement_extract",
            f"announcement {announcement_id}: {rec.prompt_chars} chars, "
            f"prompt {rec.prompt_sha256[:12]}",
            f"ok: {rec.input_tokens} in, {rec.output_tokens} out, {rec.latency_ms} ms, "
            f"{rec.attempts} attempt(s)",
        )
    elif not trace.rows:
        trace.add(
            "model",
            "announcement_extract",
            f"announcement {announcement_id}",
            "no usable model answer; checked by code only",
        )
    reasons = ",".join(str(r) for r in outcome.reasons) or "none"
    trace.add(
        "tool",
        "verify_extraction",
        "code checks of the quote, date, assessment and text",
        f"decision={outcome.decision}; reasons={reasons}; author={outcome.author_status}",
    )


def _record_unavailable(job: Job, trace: Trace, kind: ErrorKind) -> None:
    """The model is down: leave the announcement `new`, but keep a trace the admin can read."""
    with Session(job.engine) as db, db.begin():
        run = AgentRun(user_id=job.user_id, trigger="sync", started_at=job.now, finished_at=job.now)
        run.result = f"unavailable:{kind.value}"[:32]
        db.add(run)
        db.flush()
        _write_steps(db, job.user_id, run.id, trace, offset=0)


def _local_iso(moment: datetime | None, zone: ZoneInfo) -> str | None:
    return None if moment is None else to_local(moment, zone).isoformat()


def _apply(
    job: Job,
    announcement_id: int,
    change_id: int | None,
    course_code: str,
    outcome: Outcome,
    trace: Trace,
    recorder: RecordingGateway,
) -> Applied | None:
    with Session(job.engine) as db:
        try:
            with db.begin():
                state = "held" if outcome.decision is Decision.HOLD else "processed"
                claimed = db.execute(
                    update(Announcement)
                    .where(
                        Announcement.id == announcement_id,
                        Announcement.user_id == job.user_id,
                        Announcement.state == "new",
                    )
                    .values(state=state)
                ).rowcount
                if claimed != 1:
                    return None  # someone else has it (or it was removed): write nothing
                ann = repo.get_owned(job.user_id, db, Announcement, announcement_id)
                course = repo.get_owned(job.user_id, db, Course, ann.course_id) if ann else None
                if ann is None or course is None:
                    raise _Stale
                current = repo.current_plan_version(job.user_id, db)
                plan_from = None if current is None else current.version_no
                run = AgentRun(user_id=job.user_id, trigger="sync", started_at=job.now)
                db.add(run)
                db.flush()
                writer = _Writer(job, db, ann, course, change_id, plan_from)
                if outcome.decision is Decision.ACT and job.autonomy == ASK_FIRST:
                    card_ids, notice = writer.ask_first(outcome)
                    decision = "ask" if card_ids else "ignore"
                elif outcome.decision is Decision.ACT:
                    card_ids, notice = writer.act(outcome)
                    decision = "act"
                elif outcome.decision is Decision.ASK:
                    card_ids, notice = writer.ask(outcome), None
                    decision = "ask"
                elif outcome.decision is Decision.HOLD:
                    card_ids, notice = writer.hold(outcome), None
                    decision = "hold"
                else:
                    card_ids, notice, decision = [], None, "ignore"
                run.result = decision
                run_id = run.id
        except _Stale:
            return None
        return Applied(run_id, card_ids, notice, plan_from, decision)


class _Writer:
    """Writes the rows for one announcement inside step B's transaction."""

    def __init__(
        self,
        job: Job,
        db: Session,
        ann: Announcement,
        course: Course,
        change_id: int | None,
        plan_from: int | None,
    ) -> None:
        self.job, self.db, self.ann, self.course = job, db, ann, course
        self.change_id, self.plan_from = change_id, plan_from
        self.label = cards.source_label(ann.author, course.code)
        self.ref = cards.source_ref(ann.canvas_id)

    # -- helpers -----------------------------------------------------------------------

    def _assessment(self, proposal: FactProposal) -> Assessment:
        raw = proposal.assessment_id
        assessment = (
            repo.get_owned(self.job.user_id, self.db, Assessment, int(raw))
            if raw is not None and raw.isdigit()
            else None
        )
        if assessment is None or assessment.course_id != self.course.id:
            raise _Stale
        # The verifier read the course as it was in step A. If this assessment moved since, the
        # change was judged against a date that is no longer true: read it again next run.
        seen = (
            None if assessment.due_at is None else to_naive_local(assessment.due_at, self.job.zone)
        )
        if seen != proposal.old_due or assessment.status == CANCELLED:
            raise _Stale
        return assessment

    def _fact(
        self,
        proposal: FactProposal,
        assessment: Assessment | None,
        status: str,
        value: dict,
        *,
        verified: bool,
    ) -> Fact:
        fact = Fact(
            user_id=self.job.user_id,
            change_id=self.change_id,
            assessment_id=None if assessment is None else assessment.id,
            kind=proposal.kind,
            value=value,
            quote=proposal.quote,
            source_type="announcement",
            source_id=self.ann.id,
            verified=verified,
            certainty=proposal.certainty,
            status=status,
            created_at=self.job.now,
        )
        self.db.add(fact)
        self.db.flush()
        return fact

    def _value(self, proposal: FactProposal, assessment: Assessment | None) -> dict:
        zone = self.job.zone
        item = f"{self.course.code} {assessment.name}" if assessment else self.course.code
        old = None if proposal.old_due is None else from_naive_local(proposal.old_due, zone)
        new = None if proposal.new_due is None else from_naive_local(proposal.new_due, zone)
        return {
            "item": item,
            "from": _local_iso(old, zone),
            "to": _local_iso(new, zone),
            "status_before": None if assessment is None else assessment.status,
        }

    def _card(self, **fields) -> DecisionCard:
        card = DecisionCard(
            user_id=self.job.user_id,
            course_id=self.course.id,
            explanation_state="basic",
            source_ref=self.ref,
            source_label=self.label,
            created_at=self.job.now,
            **fields,
        )
        self.db.add(card)
        self.db.flush()
        return card

    # -- outcomes ----------------------------------------------------------------------

    def act(self, outcome: Outcome) -> tuple[list[int], ChangeNotice | None]:
        zone = self.job.zone
        card_ids: list[int] = []
        notices: list[ChangeNotice] = []
        for proposal in outcome.facts:
            if proposal.kind == "new_assessment":
                fact = self._fact(
                    proposal,
                    None,
                    "active",
                    {"item": self.course.code, "applied": False},
                    verified=True,
                )
                card = self._card(
                    kind="update",
                    state="applied",
                    fact_id=fact.id,
                    title=f"{self.course.code}: a new assessment was mentioned",
                    changed=cards.NEW_ASSESSMENT,
                    quote_text=proposal.quote,
                )
                card_ids.append(card.id)
                continue
            assessment = self._assessment(proposal)
            value = self._value(proposal, assessment)
            old_utc = assessment.due_at
            if proposal.kind == "cancellation":
                assessment.status = CANCELLED
                title = cards.cancel_title(assessment.name)
                effects = cards.cancel_effects(assessment.type, proposal.old_due)
            else:
                if proposal.new_due is None:
                    raise _Stale  # a date change always has a new date; anything else is odd
                assessment.moved_from = old_utc
                assessment.due_at = from_naive_local(proposal.new_due, zone)
                title = cards.move_title(assessment.name, proposal.old_due, proposal.new_due)
                effects = cards.date_effects(assessment.type, proposal.old_due, proposal.new_due)
            fact = self._fact(proposal, assessment, "active", value, verified=True)
            card = self._card(
                kind="change",
                state="applied",
                fact_id=fact.id,
                title=title,
                effects=effects,
                quote_text=proposal.quote,
                plan_from=self.plan_from,
            )
            card_ids.append(card.id)
            notices.append(
                ChangeNotice(
                    kind="cancellation" if proposal.kind == "cancellation" else "date_change",
                    course_id=str(self.course.id),
                    assessment_id=str(assessment.id),
                    old_due=None
                    if proposal.old_due is None
                    else from_naive_local(proposal.old_due, zone).astimezone(zone),
                    new_due=None
                    if proposal.new_due is None
                    else from_naive_local(proposal.new_due, zone).astimezone(zone),
                    quote=proposal.quote,
                )
            )
        self.db.flush()
        if not notices:
            return card_ids, None
        notice = (
            notices[0]
            if len(notices) == 1
            else ChangeNotice(kind="other", course_id=str(self.course.id))
        )
        return card_ids, notice

    def ask_first(self, outcome: Outcome) -> tuple[list[int], ChangeNotice | None]:
        """The student wants to be asked first: keep the verified proposal as a question."""
        card_ids = []
        for proposal in outcome.facts:
            if proposal.kind == "new_assessment":
                continue  # nothing to apply, nothing to ask
            assessment = self._assessment(proposal)
            value = self._value(proposal, assessment)
            fact = self._fact(proposal, assessment, "pending_answer", value, verified=True)
            if proposal.kind == "cancellation":
                title = f"Is {assessment.name} cancelled?"
            else:
                if proposal.new_due is None:
                    raise _Stale
                title = cards.question_title(assessment.name, proposal.new_due)
            card = self._card(
                kind="question",
                state="open",
                fact_id=fact.id,
                title=title,
                quote_text=proposal.quote,
                certainty=proposal.certainty,
            )
            card_ids.append(card.id)
        return card_ids, None

    def ask(self, outcome: Outcome) -> list[int]:
        fact = Fact(
            user_id=self.job.user_id,
            change_id=self.change_id,
            kind="unsure_change",
            value={"reasons": [str(r) for r in outcome.reasons]},
            source_type="announcement",
            source_id=self.ann.id,
            verified=False,
            certainty=outcome.certainty,
            status="pending_answer",
            created_at=self.job.now,
        )
        self.db.add(fact)
        self.db.flush()
        card = self._card(
            kind="question",
            state="open",
            fact_id=fact.id,
            title=cards.ask_title(self.course.code),
            changed=outcome.question or cards.ASK_FALLBACK,
            certainty=outcome.certainty,
        )
        return [card.id]

    def hold(self, outcome: Outcome) -> list[int]:
        fact = Fact(
            user_id=self.job.user_id,
            change_id=self.change_id,
            kind="held_announcement",
            value={},
            source_type="announcement",
            source_id=self.ann.id,
            verified=False,
            held_reason=cards.held_reason(outcome.reasons),
            status="held",
            created_at=self.job.now,
        )
        self.db.add(fact)
        self.db.flush()
        card = self._card(
            kind="held",
            state="open",
            fact_id=fact.id,
            title=cards.held_title(self.course.code),
            changed=cards.held_text(outcome.reasons),
        )
        return [card.id]


# --- the planning agent and the trace -------------------------------------------------------------


def _run_agent(job: Job, run_id: int, notice: ChangeNotice) -> AgentResult | None:
    """Step C. None when the agent could not run at all (the date change still stands)."""
    try:
        return run_planning_agent(
            RunContext(
                user_id=job.user_id,
                run_id=str(run_id),
                now=job.local_now,
                change=notice,
                trigger="sync",
            ),
            store=DbAgentStore(job.engine, now_factory=lambda: job.now),
            gateway=job.gateway,
        )
    except Exception as exc:  # noqa: BLE001 - the planner or the store failed; keep the change
        logger.error("planning agent failed (%s)", type(exc).__name__)
        return None


def _write_steps(db: Session, user_id: int, run_id: int, trace: Trace, *, offset: int) -> int:
    n = offset
    for kind, name, input_summary, output_summary in trace.rows:
        n += 1
        db.add(
            AgentStep(
                user_id=user_id,
                run_id=run_id,
                n=n,
                kind=kind,
                name=name,
                input_summary=input_summary,
                output_summary=output_summary,
            )
        )
    return n


def _finish(
    job: Job,
    db: Session,
    run_id: int,
    trace: Trace,
    result: AgentResult | None,
    card_rows: list[DecisionCard],
    decision: str,
    *,
    tokens: tuple[int, int, int] = (0, 0, 0),
) -> None:
    """Step D: the cards' plan numbers and explanation, the agent's steps, the run's result."""
    run = repo.get_owned(job.user_id, db, AgentRun, run_id)
    input_tokens, output_tokens, latency = tokens
    n = _write_steps(db, job.user_id, run_id, trace, offset=0)
    plan_to: int | None = None
    run_result = decision
    if result is not None:
        for step in result.steps:
            n += 1
            db.add(
                AgentStep(
                    user_id=job.user_id,
                    run_id=run_id,
                    n=n,
                    kind=step.kind,
                    name=step.name,
                    input_summary=step.input_summary,
                    output_summary=step.output_summary,
                )
            )
        input_tokens += result.input_tokens
        output_tokens += result.output_tokens
        latency += result.latency_ms
        run_result = f"{decision}:{result.result}"
        if result.plan_to is not None:
            plan_to = int(result.plan_to.removeprefix("v"))
    for card in card_rows:
        if card.kind not in ("change", "update"):
            continue
        if result is None or result.result == "conflict":
            card.effects = [*(card.effects or []), "Plan: not updated yet"]
            card.changed = "Your study plan will update at the next change."
            continue
        if plan_to is not None:
            # The version the agent actually built on: another writer may have saved one between
            # step B and the commit (the agent then retries from it), and Undo goes back to this.
            card.plan_from = int(result.plan_from.removeprefix("v"))
        card.plan_to = plan_to
        card.effects = [*(card.effects or []), cards.plan_effect(card.plan_from, plan_to)]
        card.changed = cards.plan_changed_text(diff(result.base_plan, result.plan))
        # "ai" only when there is text that passed the number guard; an empty or unchecked
        # explanation is a "Basic update" (the screen shows its fallback line for it).
        explanation = result.explanation
        has_text = bool(explanation.text) and explanation.numbers_checked
        card.explanation_text = explanation.text if has_text else None
        card.explanation_state = "ai" if has_text else "basic"
        card.numbers_checked = has_text
    if run is not None:
        run.finished_at = job.now
        run.result = run_result[:32]
        run.input_tokens = input_tokens
        run.output_tokens = output_tokens
        run.latency_ms = latency
