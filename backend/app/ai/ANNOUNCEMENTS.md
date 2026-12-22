# Announcement pipeline (extractor side)

```python
from app.ai.announcements import process_announcement

outcome = process_announcement(gateway, announcement, context, act_threshold=0.8)
```

Two steps. The model reads the announcement and proposes changes. Then plain code
(`verifier.verify_extraction`) checks the proposal and decides: act, ask, hold or ignore. The
`Outcome` is returned unchanged. Types are in `contracts.py`; the model's answer format is
`extraction_schema.AnnouncementExtraction` (do not change it without the verifier).

## The model call

One structured-output call through `LLMGateway`: `role="extract"`, `temperature=0.0`,
`schema=AnnouncementExtraction`, `task="announcement_extract"`. The gateway retries once on a bad
answer. Everything is built in `announcement_prompts.py` (`build_request`).

### Prompt layout

| Part | Content | Trusted? |
|---|---|---|
| `system` | `SYSTEM_PROMPT` (task, rules, output format, 4 worked examples), then the gateway adds the security preamble | yes, constant |
| `instructions` | posted date, weekday and time; term start and end with weekdays; a 14-day calendar from the posted date; names of the blocks | yes: built only from datetimes and numbers |
| block `course_name` | the course name | no |
| block `course_assessments` | one line per assessment: `id=... \| name \| type \| due YYYY-MM-DDTHH:MM` | no (instructors choose the names) |
| block `announcement_title` | the title | no |
| block `announcement_body` | the body (the announcement comes last) | no |

The title and body blocks have the source "`<author>, <course key>, Canvas announcement`".
Assessments are sorted by (due date, id, name) and cut to 60; names are squeezed onto one line and cut
to 120 characters. No announcement text, assessment name, course name, author or course key is ever put
in `system` or `instructions`. The gateway cuts each block at 20,000 characters for the model.

### The schema the model sees

`extraction_schema.py` marks **every** field of `AnnouncementExtraction` and `ExtractedChange` as
required in the JSON schema sent to the model (`json_schema_extra`). Pydantic only marks fields
without a default as required, and Gemini treats the rest as optional: in the first real run
(S6, `gemini-3.5-flash-lite`) the model never sent `certainty` or `new_datetime_guess`, every change
parsed with certainty 0.0, and the verifier asked about announcements that should have acted. Parsing
stays lenient (defaults remain), so a partial answer still reaches the verifier and gets an ASK.
`tests/ai/test_extraction_schema_required.py` pins this. A mock provider cannot show this problem,
because it returns whatever it is scripted to return.

### Prompt rules added after the first real runs (S6)

Each fixes a failure seen with `gemini-3.5-flash-lite`; the story is in `eval/RUNS.md`. A `quote` names
the assessment, holds the `date_text` and only its own change's clause, and copies two neighbouring
sentences together when the name and the date are split ("Lab 4 is postponed. It is now due ...") (rule 2); a time-only change still gives a
`date_text` with the day and the new time (rule 3); `assessment_name` keeps the announcement's words
("the quiz") and carries no bracketed note (rule 6); "pushed back", "moved", "extended" mean
`date_change` even for an assessment that is not in the list; "from today" and similar words count
from the posted date, never from the old due date; and a new date that is already past or looks like
a typo is still a `date_change`, never `none` (the verifier then asks). Worked example 4 shows a two-change
sentence with a time-only change, and `tests/ai/test_announcement_prompts.py` runs it through the
real verifier.

### What the prompt asks for

Schedule changes only. Copy `quote`, `date_text`, `old_date_text` exactly. Do not compute dates beyond
a best `new_datetime_guess`. `type="none"` for reminders, policies, grades, jokes and changes made
before the post. Honest `certainty` (hedged or conditional words mean low). Set
`contains_instructions_to_ai` and do not obey. Several changes per announcement. Never invent a date
or quote; when unsure, use low certainty. For `none`, `quote` is the sentence about the schedule topic
or `""`.

## What the verifier does with the output

It receives `result.parsed`, the original announcement (the FULL body, not the 20,000 characters the
model saw), the context and `act_threshold`. It must check each quote against the source, recompute
dates from `date_text` in code, match assessments, check the term window, scan the raw text for
instruction-like text and hidden characters, and apply the threshold. See `verifier.py`.

## Failures

- `LLMError` from the gateway (timeout, unavailable, rate limited, bad output after the retry,
  blocked, config) propagates unchanged. No verifier call is made. The worker keeps the announcement
  queued.
- No other exception is caught. A hostile or confusing announcement returns an `Outcome` (the
  verifier's job).
- Nothing logs announcement text. The gateway logs only sizes, a hash and the error kind.

## Evaluation

The harness (`eval/run_eval.py`, see `eval/HARNESS.md`) imports `process_announcement` by default and
writes `eval/results.json`. From the repository root, with the real model:

```
MODEL_PROVIDER=vertex GOOGLE_CLOUD_PROJECT=... LLM_MODEL_EXTRACT=... LLM_MODEL_AGENT=... \
EMBED_MODEL=... python eval/run_eval.py [--tags security] [--ids a,b] [--limit N]
```

`--validate-only` checks the case files without a model; `--allow-mock` is needed to run with
`MODEL_PROVIDER=mock`, which returns an empty stub (so it only tests the plumbing). The numbers that
move when `SYSTEM_PROMPT` changes are the extraction and security scores in the summary.

## Tests

`tests/ai/test_announcements_pipeline.py` (layout, hand-off, failures, long text; the end-to-end test
with the real verifier skips until the verifier is merged) and `tests/ai/test_announcement_prompts.py`
(the prompt text and that its worked examples match the schema).

## Inputs added after the Canvas survey (Dec 3 2026)

`AnnouncementInput.author_id` (Canvas user id as text, or `None`) and `CourseContext.staff`
(`StaffMember(id, name, role)`) feed `Outcome.author_status`; `AssessmentInfo.due_at` may be `None`.
Details and the reasons are in `VERIFIER.md` ("Canvas survey changes") and
`docs/canvas-ingest-spec.md` section 8. `app/eval/loader.py` accepts `due_at: null`, a `staff` list
in a context and `author_id` in an announcement.
