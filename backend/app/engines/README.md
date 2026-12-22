# Engines (A2)

Every number the student sees comes from plain deterministic Python here, not from the model:
grades, confidence, busyness, study blocks and plan changes. Standard library only. No
database, network, model, `datetime.now()` or unseeded randomness: time is always the `now`
parameter. Tests: `cd backend && MODEL_PROVIDER=mock python -m pytest tests/engines -q`.

| Module | What it does |
|---|---|
| `confidence.py`, `confidence_config.json` | `compute_confidence` and the nine signals, `combine`, `shrink`, `label_for`, `blend`, `lead_days`, `confidence_from_record` |
| `planner.py` | `build_plan`, `replan`, `LeadTimePolicy`, `PlannerSettings`, `plan_violations`, `mark_done` |
| `plandiff.py` | `diff`, `invert`, `apply` (Undo and Redo) |
| `plantypes.py` | Frozen dataclasses: `Assessment`, `CalendarEvent`, `Block`, `BlockReason`, `NotFit`, `PlannedItem`, `Plan` |
| `grades.py`, `busyness.py` | Written separately (grade math, letters, week score). The planner does **not** import `busyness`; it takes the scores as a plain map. |

## Confidence

The spec is `docs/confidence-spec.md`; the audit of the code against it is `docs/confidence-audit.md`.
Every weight, threshold, exponent, window and clamp is in `confidence_config.json`, whose `version`
is stored on every snapshot, so an old score can be reproduced. Nothing here calls a model: the only
model input is signal F, scored by `app/ai/feedback.py` and passed in as plain numbers.

```
conf = 0.90*G + 0.02*T + 0.03*F + 0.02*E + 0.02*K + 0.01*V
G    = 0.65*L + 0.15*R + 0.15*A + 0.05*Z
```

| Signal | What | No data when |
|---|---|---|
| L | `min(1, grade / target) ^ 3` (target is the goal, or 90 if none, and the Why panel says so) | nothing graded |
| R | slope of the last 3 to 5 scores in points a week, clipped to +-10, mapped to [0, 1] | fewer than 3 items, or all on one day |
| A | mean score relative to the target (all graded work, not one type) | nothing graded |
| Z | z-score against the class, mapped to [0, 1]; needs a class standard deviation or quartiles | Canvas gives only the class mean today, so **always** for now |
| T | on-time submissions over submissions due so far (missing counts as late) | nothing due yet |
| E | mean of `clip(hours before due / 72)`; late counts 0 | no submissions |
| K | `1 - clip(stdev(scores) / 25)`, averaged with the same for timing | fewer than 4 graded items |
| F | weighted mean of the model's strength scores for instructor comments | no instructor comments scored |
| V | `1 - stress` over 14 days | Study Buddy is not built, so **always** for now |

A signal with no data is dropped and the other weights renormalised (R11). Z is the exception: its
weight folds into L. If there is no grade there is no score; the class then uses the shrinkage target.
Early in the term the score is shrunk: `lambda = min(1, graded_weight / 0.25)`,
`final = lambda * conf + (1 - lambda) * mean(other classes' raw scores)` (0.75 with none), so one low
first grade cannot label a class by itself (it stops protecting at about 8% of the grade).

Labels: Needs attention below 0.70, On track 0.70 to 0.85, Strong above 0.85 (both edges are On
track). `value` is rounded half up to 3 places and compared as a decimal.

The student's own value is averaged with Runway's: `planning = (student + runway) / 2`. The planner
reads the planning value, never Runway's raw one (R25).

The public functions are `compute_confidence(ConfidenceInputs, ...)`, one function per signal,
`combine`, `shrink`, `label_for`, `blend`, `lead_days`, `hours_multiplier`,
`critical_gap_level`, `should_make_card` and `confidence_from_record(record)` (it keeps only the
numeric inputs, so a name or email in a row cannot change the result; a fairness test checks it).
`ConfidenceInputs` has no field for a name or any demographic.

Tests: `tests/engines/test_engines_confidence.py` (the six vectors, the boundaries, invariants over
random inputs, each signal, the config), `tests/fairness/` (pairs, sweeps, personas).

## Planner

`build_plan(*, assessments, labels, confidence=None, events=(), now, week_busyness=None, policy, settings)` (`confidence`: class key to planning confidence; a class missing from it uses its label) and
`replan(previous, *, same arguments)` return a `Plan(blocks, not_fitting, items)`.

- `labels`: class key to confidence label (use `effective_label`). A class missing from the map
  is planned as On track.
- `week_busyness`: Monday of a week (a `date`, not a `datetime`) to a score 0 to 100 (from
  `busyness.week_score`). Empty or `None` means no week pulls work earlier.
- Datetimes may be naive or aware but must all be the same kind as `now`; the day window uses
  `now`'s tzinfo. DST transitions are not handled specially.
- **Date-only due** (`Assessment.due` is a `date`, like the demo finals "2026-12-16") is
  accepted and read as **9:00** that day (`DATE_ONLY_DUE_TIME`): an exam on a date-only day is
  most likely in the morning, and an early due time is the safe side (no block can land after a
  morning exam). Pass a real time when the syllabus has one.
- Bad input raises `PlannerInputError` (a `ValueError`) whose message names the field: `now` not
  a datetime; minutes not a positive int (NaN, 45.5 and `True` are rejected); unknown kind or
  label; empty or duplicate id; naive mixed with aware; an event ending before it starts; a
  `week_busyness` key that is a datetime or not a Monday, or a score outside 0 to 100 or NaN.
  `LeadTimePolicy` rejects negative or non-int day counts and week thresholds outside 0 to 100.

### Lead time (`LeadTimePolicy`, all fields configurable)

```
lead_days  = {Needs attention: 6, On track: 4, Strong: 2}[label]
           + {quiz: 0, essay: 0, project: 0, exam (midterm): 1, final: 3}[kind]
busy_pull  = 2 if score(due week) >= 80, 1 if >= 60, else 0
window     = [max(now, day_start of (due date - lead_days - busy_pull)), due]
```

The label table above is the **fallback**, used only for a class with no planning confidence
(and by older tests). In the app every class has one, and the planner then follows the confidence
spec (`docs/confidence-spec.md`, section 9):

```
lead_days  = ceil( base(kind) * (1 + 3 * (1 - planning_confidence)) )     R23
             base: quiz 1, exam 3.5, final 6, essay 5, project 5, other 1 (from the config)
minutes    = default minutes of the kind * (1 + 3(1 - c)) / (1 + 3(1 - 0.85))   R24 (1.0 at c = 0.85)
collision  = two assessments of different classes due within 7 days: the lower-confidence class
             starts first and the stronger class gets a sprint of at most 4 days            R26
```

Lead days are rounded **up** to whole days because the schedule works in days, so prep never starts
later than the formula says. A weaker class therefore starts earlier, and an assessment due in a Heavy
or Crunch week starts 1 or 2 days earlier (that pull is kept; it is busyness, not confidence).

### Placement

- Assessments are handled in order of (due, id). Study time = `minutes` or the default by kind
  (`PlannerSettings.default_minutes_by_kind`: quiz 180, essay 360, project 480, exam 360,
  final 480), rounded up to 15 and at least 30.
- Time is split into sessions of `block_minutes` (default 120, allowed 30 to 150); no session is
  shorter than 30 or longer than 150.
- Each session goes into the **earliest** free slot in the window, on a day this assessment does
  not already use (second pass allows the same day), inside the day window (default 8:00 to
  22:00), under the daily cap (default 360 study minutes), on the 15-minute grid, ending at or
  before the due time, and not overlapping any event or block. If a full session does not fit, it
  is shortened in 15-minute steps down to 30. A remainder of 30 or more goes back in the queue;
  remainders under 30 are pooled and, once they add up to 30, tried as sessions too; whatever is
  still under 30 at the end is cut.
- If the window is full, the session goes in the **latest** free slot between `now` and
  `min(window start, due)`: it is **moved** (`BlockReason.code = "moved_earlier"`), and still ends
  by the due time.
- If a session cannot be placed even at 30 minutes, its time is **cut** and the planner keeps
  trying the rest of the queue.
- If less than 30 minutes is still needed after kept blocks (on replan), it is cut, the same
  answer the first build gave, so a replan with unchanged input changes nothing.
- Past-due assessments (due at or before `now`) get no blocks and no cut entry (no overdue lists).

### Not everything fits

`Plan.not_fitting` holds one `NotFit` per assessment and kind, empty when everything fits:

- moved: "2 h of ECON Quiz 8 prep to Sat Dec 5, because the 4 days before it are full."
- cut: "1 h of ECON Quiz 8 prep, because there is no free 30-minute slot before it is due Thu Dec 3."
- cut: "1 h of ECON Quiz 8 prep, because it is due in 20 minutes."

The caller joins these into `notEverythingFits.cut` / `.moved`.

### Block reasons

Each block has a structured `BlockReason` (code, assessment, class, kind, label, due, lead days,
busy pull, week score) and a `why` sentence from a template, for example
"Essay 3 is due Fri Dec 4. ENGL needs attention, so prep starts 6 days ahead." plus, when it
applies, "The week of Mon Dec 7 is busy (65/100), so it starts 1 day earlier." Day and month names
come from fixed tables, not the process locale.

### Ids and replan

Block ids are `blk_<assessment id>_<seq>`. `replan` keeps, byte for byte:

- every block marked done (even if its assessment changed or moved before it);
- every open block whose assessment's `PlannedItem` (due, kind, minutes, label, lead days, busy
  pull, title, class) is unchanged and which is still valid (starts at or after `now`, not on an
  event).

Other open blocks are dropped and their time is placed again; the new blocks reuse the dropped
ids in time order, then take the next sequence numbers, so ids do not churn. Done minutes count
toward the assessment's study time. Missed blocks (in the past, not done) are re-placed quietly.
Time that was cut before is tried again, which can only add blocks. "Moved" notes are rebuilt from
kept blocks whose `reason.code` is `moved_earlier`, so they survive a replan. **`replan(p, x) ==
p` when `p = build_plan(x)` and nothing changed** (also with some blocks marked done; tested over
600 seeded inputs, including `now` with seconds).

`plan_violations(plan, assessments=..., events=..., now=..., settings=...)` lists broken hard
rules (empty when valid): duplicate ids, unsorted blocks, any overlap between blocks (not just
neighbours), length outside 30 to 150, off-grid times, a day over the daily cap (done blocks
count), and for open blocks: ending after the due time, starting before `now`, outside the day
window, on an event, and outside the lead window from `plan.items` (a `lead_time` block must start
on or after the window start, a `moved_earlier` block must end by it). S2 can use it to check a
plan an agent proposes.

### Saving and reloading (what S1 must store)

`Plan.to_dict()` returns a JSON-safe dict `{format, blocks, not_fitting, items}`; datetimes are
ISO 8601 strings with their UTC offset (aware) or without (naive), dates are ISO dates.
`Plan.from_dict(d)` reloads a plan equal to the original (tested with `json.dumps`/`loads` over
200 random plans, and replan from the reloaded plan equals replan from the original). **Store the
whole dict** (for example one JSON column on `plan_versions`, or rebuild exactly these fields
from `plan_blocks` rows): `replan` needs `items` to know which assessments changed, and `apply`
needs every block field (`reason`, `why`, `done`) to match. Storing only block times loses the
minimal diff. A zone-aware `now` reloads as a fixed offset, which compares equal.

### Determinism

Inputs are sorted before use; no set or unsorted dict is iterated; outputs are tuples sorted by
(start, id). A test runs the planner under `PYTHONHASHSEED=1`, `2` and `random` and compares
the `repr` byte for byte.

## Plan diff

`diff(old, new)` returns `PlanDiff(added, removed, changed, not_fitting_before/after,
items_before/after)`. `changed` holds whole before and after blocks with a kind (`moved`, `done`,
`undone`, `changed`) plus `before_digest` / `after_digest`, the SHA-256 of each whole plan's
canonical JSON (`plan_digest`). `invert` swaps the sides. `apply(plan, d)` raises `PlanConflict`
unless the metadata and every removed or changed block match, no added id exists, **and**
`plan_digest(plan) == d.before_digest`, so a plan with an extra block or an untouched block marked
done since is refused. `apply(apply(p, d), invert(d)) == p` exactly, including ids, reasons and
`why` text (tested over 200 random replans). `PlanDiff.to_dict()` / `from_dict()` save and reload
a diff for Undo and Redo.

## Tests

| File | What it covers |
|---|---|
| `test_engines_confidence.py` | demo values, Quiz 3 drop, blend (single rounding), label edges and float traps, Why rows contain only used numbers, the four hard rules (habit rule over 5,000 random inputs), monotonic in grade, caps (habits, class mean both ways, days early), early-term cutoff at 2 vs 3, input validation, 500 random inputs stay in [0, 1] |
| `test_engines_planner.py` | demo week, lead policy and busy pull, weaker class first, adversarial cases (due in 20 min, at `now`, in exactly 30 min, two exams and one event, empty input, past due), moved and cut reasons, shrink to 30, keep trying after a failure, daily cap, `now` with seconds, typed input errors, date-only due, `plan_violations` catching each rule, replan cases, no-op replan over 600 inputs, stdlib-only imports, hash-seed determinism, 200 random inputs |
| `test_engines_plandiff.py` | round trip with added, removed, moved and done blocks, conflicts (including extra block and untouched block marked done), JSON save and reload of plans and diffs, 200 random replans for minimal diff, 200 for round trip and 200 for reload |

## Open decisions

1. Confidence weights are calibrated to six demo targets; with real data they should be checked
   against a few hand-labelled classes.
2. Trend, ENGL feedback and graded counts are chosen inputs (table above). The ingest path (S1)
   must compute `trend_points` (recent scores minus own average) and classify feedback into the
   two counts; the classification is not done here.
3. Grade shown in the Why row (83.1 vs 84.5), see above.
4. Date-only dues are read as 9:00 (see Planner). Change `DATE_ONLY_DUE_TIME` if a human
   prefers end of day; that risks blocks after a morning exam.
5. The planner fills the earliest free slots (so most blocks start at 8:00). Preferred study
   hours per student are not modelled.
6. `label` is from Runway's value and `effective_label` from the blend. The planner uses the
   blend, so a student who lowers their own value can make a class start earlier.
