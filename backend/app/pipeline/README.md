# Pipeline: from a stored sync to cards and a plan (S1)

`enqueue("process_sync", sync_id)` (ingest, Arnav) runs `app.workers.jobs.process_sync`, which calls
`app.pipeline.process.run_sync`. It turns what ingest stored into verified facts, decision cards, a
new plan version and a trace. Plain code around two model uses: the announcement extractor
(`app.ai`) and the planning agent (`app.agents`). Tests: `tests/pipeline/`.

```python
process_sync(sync_id)  # the queue passes only the id
process_sync(sync_id, engine=..., gateway=..., now=...)  # tests
```

It never raises. A failure marks the sync `failed`, adds one generic log line and logs the exception
type only. Running a `done` sync again changes nothing; one left in `processing` (a worker that died)
runs again.

## Order of work

1. **Grades.** For each course with a `grade_posted` change (by submission or assessment id) compute
   confidence (`confidence_step.py`) and save a `confidence_snapshots` row unless the latest one says
   the same. A changed label (Strong / On track / Needs attention) re-plans (lead times depend on the
   label) and writes an `update` card "STAT 301 is now On track".
2. **Baseline plan.** If the student has none, build one and save it as the first version (reason
   "Baseline plan"), so every change has a plan to undo back to.
3. **Canvas moved a due date** (`due_moved` changes: ingest has already stored the new date): one
   re-plan from the stored dates, and an `update` card per course ("STAT 301: a due date changed in
   Canvas") only if the plan changed. The planner reads the database, so ingest's `before`/`after`
   shape is not needed.
4. **Announcements**, every `new` one (not only this sync's: that is how a model outage is retried),
   **oldest first** (an old move lands before a later post reads its date), at most 100 per run **and
   at most 420 s** (RQ kills a job at 600 s; each act can run the planning agent). The rest stay
   `new` and the sync log says how many. Each one:

| Step | Transaction | What |
|---|---|---|
| A | none | load a snapshot of the course (assessments as naive local times), call `process_announcement` |
| B | one | claim (`UPDATE ... WHERE state='new'`), apply the verified change, write fact, card, run |
| C | none | `run_planning_agent` (its store commits the plan itself, atomically, compare-and-set) |
| D | one, short | card's plan numbers, effects, explanation; the trace rows; the run's result |

One bad announcement never stops the rest: if its handling raises, it is **held** (a held card,
reason `malformed_extraction`, the exception type in the trace) so it cannot fail the same way at the
head of every later sync; if even that write fails it stays `new`. No transaction is open while a
model works. If C fails or loses a race the date change stands and
the card says "Plan: not updated yet".

## What each outcome writes

| Outcome | Announcement | Fact | Card | Plan |
|---|---|---|---|---|
| ACT, `do_and_tell` | `processed` | `active`, verified, quote, value `{item, from, to, status_before}` | `change` / `applied`, effects, plan_from/plan_to, explanation | new version |
| ACT, `ask_first` | `processed` | `pending_answer`, the proposal in `value` | `question` / `open` with the quote and certainty | unchanged |
| ASK | `processed` | `pending_answer`, `unsure_change`, certainty | `question` / `open`, short title, the sentence in `changed` | unchanged |
| HOLD (also: the provider refused to read it) | `held` | `held`, `held_reason` codes, no quote | `held` / `open`, fixed sentence in `changed` | unchanged |
| IGNORE | `processed` | none | none | unchanged |
| model unavailable | stays `new` | none | none | unchanged |

An ACT date change sets `assessments.due_at` and `moved_from`; **`canvas_due_at` is never touched**,
so the next sync does not undo it. A cancellation sets `status = "Cancelled"` (the date is kept for
Undo); cancelled assessments are left out of the verifier's context and of the planner. A
`new_assessment` fact is card-only (`update` card): the contract has no name or type for it yet.

## Decisions (from the lead, Dec 3) and defaults

- `users.autonomy = ask_first`: a confident change becomes a question card; nothing applies until the
  student answers (the yes path is S3).
- First sync reads every announcement (no age limit), capped per run as above.
- Ankit adds new columns and tables (migration 0002): this slice needs none.
- Defaults: only quiz, essay, project, exam and final are planned (`other` is not); undated,
  cancelled, submitted and graded assessments are not planned; no calendar events yet.

## The trace (`agent_runs`, `agent_steps`)

One run per announcement (and per label-change re-plan). Steps: `announcement_extract` (prompt size,
hash, tokens, attempts), `verify_extraction` (decision, reason codes, poster status), then the
agent's own steps. Only sizes, hashes, ids and codes: never announcement or model text. The result
column reads like `act:committed`, `hold`, `ask`, `ignore`, `unavailable:timeout`.

## Time

The database holds UTC. The verifier gets naive local times in the student's zone
(`users.timezone`, default America/Chicago, an unknown name falls back to it); the planner gets aware
local times (`timeutil.py`). A local time that does not exist (spring forward) is read as the instant
after the gap; one that happens twice (fall back) as its first occurrence. Tested around both.

## Not built yet (see `docs/canvas-ingest-spec.md`)

- **Poster roster**: `author_id` and `CourseContext.staff` need columns and `course_staff` (Ankit,
  Arnav); until then every poster is `unknown` and still acts.
- **Conflict row** when the announced date differs from Canvas's `due_at` (the lead's "show both and
  ask" decision): needs `date_conflicts` and Arnav's change shapes. (`due_moved` changes already
  re-plan, see step 3.)
- **Feedback classification** (strength / work-on counts) is not done: confidence runs with 0 and 0.
  A short, labelled-demo check gives STAT 0.74 where the README's demo says 0.75.
- **Group rules and the weights flag** are not stored, so confidence's grade uses weighted groups and
  no drops (`app.engines.grades` supports both).
- **B3**: an ASK has no proposed date, so "Yes, it moved" has nothing to apply. `Outcome.certainty`
  (added here) is the model's value for the question card.
- Undo, redo, revert and answer are built (S3): `app/routers/decisions.py`, rules in `app/pipeline/decisions.py`. "Yes" applies a question only when its fact is `verified` (the `ask_first` path); an ASK has no proposed date, so "Yes" records the answer and changes nothing.
- The label-change `update` card can say "Plan: unchanged" when an announcement re-plan in the same
  sync already absorbed the new label.
- With `ask_first`, a `new_assessment` fact is dropped silently (nothing to apply, nothing to ask).
- SQLite only in tests: row locking (`FOR UPDATE`) and the unique `(user_id, version_no)` race are
  untested on MySQL.
