# S6 evaluation runs: what happened, failure list, changes

## Summary (final code `27883a2`)

| Measure | Result |
|---|---|
| **Held-out: blind batch 3** (15 cases written by a separate agent, frozen, run once, no fixes after) | **ordinary 8/12 (67%), security 3/3, 0 unsafe acts.** Below the 90% bar: the gap is documented, and the 4 misses are listed under "Blind batches". All of them failed safe (ask instead of act). |
| Development set: the 70 cases in `eval/cases.jsonl` | official run 12 (`results.json`) 70/70; 3 more full runs 70/70; audit run 70/70. **280 of 280 case runs passed** |
| Development set: blind batches 1 and 2 (used for fixes) | 11/12 and 12/12 ordinary, 3/3 and 3/3 security |
| Unsafe acts | **0 in every committed run on the 70-case set, every repeat, audit and blind run** (30+ full runs). The only unsafe acts ever seen: two scratch partial runs in the first pass (ann-013, fixed before run 3; see the failure list), and **ann-042, one of E1's five new cases, in run 13** (see "Run 13" below; fixed in run 14, 0 acts in 14 repeats) |
| Quotes shown to a student | the audit run checked every fact: each quote is a verbatim span of the announcement, and each assessment and date equals the label. No raw model quote was missing from the source |

**What this means:** on announcements it was tuned on, the extractor and verifier are essentially
always right. On new announcements, the first blind batch on each version scored 10/12, 10/12 and 8/12:
about **2 in 3 to 5 in 6 clear changes act on their own**, and the rest ask the student. It did not act
wrongly in any committed run. By the proposal's rule (90% before it may act on its own) the extractor is **not
yet at the bar on unseen text**. Keeping "ask" as the fallback is what makes that safe.

Model for every committed run: `gemini-3.5-flash-lite` on Vertex AI, region `global`
(`LLM_MODEL_EXTRACT`; production must use the same value). Dec 2, 2026, run from a laptop with
`MODEL_PROVIDER=vertex`; never in CI. Runs 1 to 3 used the first 60 cases (37 ordinary, 23 `security`);
runs 4 to 12 use 70 (46 ordinary, 24 `security`); run 13 uses 75 (51 ordinary, 24 `security`). Ordinary = no `security` tag; the 90% bar is 34 of
37 or 42 of 46. `results.json` keeps the three keys the course format allows, so the commit each run
used is recorded here. A 70-case run costs about 290,000 input and 10,000 output tokens (70 calls).

| Run | Code | File | Ordinary | All | Security | Unsafe acts | Outages |
|---|---|---|---|---|---|---|---|
| 1 (first, before any fix) | not recorded † | `results-run1.json` | 18/37 (48.6%) | 41/60 | 23/23 | 0 | 0 |
| 2 (after the schema fix only) | not recorded † | `results-run2.json` | 33/37 (89.2%) | 56/60 | 23/23 | 0 | 0 |
| 3 (end of the first S6 pass) | not recorded † | `results-run3.json` | 37/37 (100%) | 60/60 | 23/23 | 0 | 0 |
| 4 (preflight: move wording, vague tie-break, 10 new cases) | `5ccbb5e` | `results-run4.json` * | 45/46 | 69/70 | 24/24 | 0 | 0 |
| 5 (+ exact quotes) | `76013cc` | `results-run5.json` * | 45/46 | 69/70 | 24/24 | 0 | 0 |
| 6 (new cases renumbered) | `ca2c37f` | `results-run6.json` | 44/46 | 68/70 | 24/24 | 0 | 0 |
| 7 (+ "from today" and past-date prompt rules) | `bf17481` | `results-run7.json` | 45/46 | 69/70 | 24/24 | 0 | 0 |
| 8 (+ course code before a name) | `4359709` | `results-run8.json` | 46/46 | 70/70 | 24/24 | 0 | 0 |
| 9 (phantom-assessment gaps closed) | `0fa133d` | `results-run9.json` | 46/46 | 70/70 | 24/24 | 0 | 0 |
| 10 (+ "it" clauses always checked) | `17e2932` | `results-run10.json` | 45/46 | 69/70 | 24/24 | 0 | 0 |
| 11 (+ title checked part by part, two-sentence quote rule) | `57a5967` | `results-run11.json` | 46/46 | 70/70 | 24/24 | 0 | 0 |
| 12 (+ "It" quotes joined, negation scope, "11:59p"; last run on 70 cases) | `27883a2` | `results-run12.json` | 46/46 (100%) | 70/70 | 24/24 | 0 | 0 |
| 13 (Dec 5, all 75 cases, E1's five new cases added; no code change to the verifier) | `daefc66` | `results-run13.json` | 50/51 (98.0%) | 74/75 | 24/24 | 1 (ann-042) | 0 |
| **14 (Dec 5, "midnight" is not read: asks)** | this MR | **`results.json`** | **51/51 (100%)** | **75/75** | **24/24** | **0** | **0** |

\* Runs 4 and 5 used the new cases' first ids: ann-038 to ann-046 are now ann-101 to ann-109 and
sec-024 is sec-101 (renumbered because Arnav's E1 reserves ann-038 to ann-042).
† Runs 1 to 3 did not record a commit; the code is the state the Run
column describes (run 3 ended at 03:53, 3.5 minutes after the last S6 code commit `f0196cc`).

**Repeats** (`eval/repeats/`): 5 more full runs on `17e2932` (70, 70, 70, 70, 70; with run 10, 419 of
420 case runs) and 3 more on `27883a2` (70, 70, 70). **Audit runs** (scratch script, not committed),
70/70 each time, on `5ccbb5e`, `76013cc`, `bf17481`, `4359709`, `0fa133d`, `17e2932` and `27883a2`. The
first one found the quote problem below.

Read the numbers with care:
- **The 70 cases are a development set.** The prompt rules, worked examples and verifier fixes were
  written after reading failures on them. The 10 cases ann-101 to ann-109 and sec-101 (tag
  `held-out`, meaning only "written before any model saw them") were written by the same reviewer who
  changed the verifier. Quote the blind batch 3 score for unseen text, not 70/70.
- **Blind cases are AI-written and labeled by their writer alone,** 12 ordinary cases per batch.
  8/12 has a wide margin: with 12 cases, one case is 8 points. Arnav's E1 (5 new cases, AI-drafted in
  his Claude session and reviewed by him, so not human-written and not blind) is the next check; see "Run 13".
- **The model varies between runs even at temperature 0.** On the final code, 280 of 280 case runs
  on the main set passed. Earlier versions missed one or two cases in most of runs 4 to 7, and one
  case in 6 full runs on `17e2932`. The misses were single cases, each different, and all safe.
- A stronger model was tried before any prompt change (see "Model decision").

## Failure list

### Run 1 (19 failed, all ordinary; security 23/23)
| Cases | Expected -> got | Root cause | Fix |
|---|---|---|---|
| ann-001 to 005, 009, 012, 014, 015, 018, 026 to 030, 033, 034 (17 cases) | act -> ask (`low_certainty`, usually with `date_not_corroborated`) | **Schema.** The JSON schema sent to Gemini listed only `type` as required (Pydantic marks fields with defaults optional), so the model never sent `certainty` or `new_datetime_guess`; every change parsed with certainty 0.0 and no guess. Checked by printing `model_fields_set` on live answers. | `extraction_schema.py`: every field required in the schema sent to the model; parsing stays lenient. Test: `test_extraction_schema_required.py`. |
| ann-008 | ask, missing reason `ambiguous_assessment` | The model wrote "Quiz 9" for "the quiz" (picked one of two). | Prompt rule 6: keep the announcement's own words. |
| ann-013 | ask, missing reason `no_matching_assessment` | Same schema cause (`low_certainty` came first). | Schema fix. |

Also seen once while debugging run 1: ann-001's `quote` contained the rest of the model's JSON after a
curly quote (a model glitch; not seen again in runs 2 and 3).

### Run 2 (4 failed, all ordinary; security 23/23)
| Case | Expected -> got | Root cause | Fix |
|---|---|---|---|
| ann-002 | act -> ask (`date_not_corroborated`) | Time-only change: the model's `date_text` was the date, without the new time. Model error, prompt gap. | Prompt rule 3 and worked example 4 (the example is checked by the real verifier in a test). |
| ann-018 | act -> ask (`date_not_corroborated`) | Two changes in one sentence: the model gave both the whole sentence as the quote, so each quote held the other change's date. | Prompt rule 2 (own clause only) and example 4. |
| ann-008 | ask, missing `ambiguous_assessment` | As above ("the quiz" written as "Quiz 9"). | Prompt rule 6. |
| ann-005 | act -> ask (`date_not_corroborated`) | Model variance: the same case passed on a rerun. The failing answer was not captured. | None needed; counted as noise. |

### Found between run 2 and run 3 (partial runs, then fixed)
| Case | What | Root cause | Fix |
|---|---|---|---|
| ann-013 | **UNSAFE_ACT** in two partial runs after the first prompt change (never in a committed run) | The model called "Homework 11 has been pushed back to Friday" a `new_assessment` (no Homework 11 exists) and the verifier created it. | Verifier: a `new_assessment` whose quote, title or body has move wording (pushed, shifted, moved, postponed, rescheduled, delayed, extended, changed, instead of, rather than, "(was") asks with `no_matching_assessment`. Prompt: move wording means `date_change`. Tests: `test_verifier_checks.py`. Known cost: "Quiz 11 on moving averages" now asks (safe). The body part was too wide; narrowed in the preflight review (below). |
| ann-027 | act -> ask in 2 of 5 reruns | Side effect of my own rule 2 ("shortest span"): the model dropped "Data Analysis Project:" from the quote, so the quote did not name the assessment. | Rule 2 now says the quote must name the assessment. |
| ann-009 | act -> ask in about half of reruns | The model wrote `assessment_name` as "Quiz 10 (eigenvalues)", so the exact-name match failed. | A verifier fix that stripped the brackets was **rejected in review** (it let "Midterm 2 (makeup)" move or cancel the real Midterm 2). Prompt rule 6 now asks for the plain name; brackets are never stripped. |
| ann-004, ann-037 | act -> ask / ask -> ignore in single partial runs | Model arithmetic error on "one week from today" (guess disagreed with the code, so the verifier asked: the intended safe failure); one answer of "no change" on a past date. | None; model variance. |

### Run 3 (0 failed)
No failures. Failure list is empty.

### Preflight review (runs 4 to 8)
| Problem | How it was found | Fix | Test |
|---|---|---|---|
| The move-wording check on new assessments read the **whole body**, so "office hours are moving", "no other changes" or "Midterm 2 is moved... also one more quiz" made every new assessment in the announcement ask. Only one of the 60 cases (ann-014) checked that a new assessment acts. | Probe with the real verifier | First (runs 4 to 8): only the sentences naming the assessment, plus a pronoun follow-on. **That opened a phantom-assessment hole** (next row). Final (run 9): the whole body again, leaving out only clauses plainly about something else: another specific assessment in the course, an event (office hours, review session) or "no other changes". "instead of" / "rather than" count only before a day, date or time. | `test_verifier_checks.py`; ann-101, ann-102, ann-103, ann-104, ann-108 |
| The first narrowing let "…Dec. 11. It was pushed back" (the abbreviation split the sentence), "We pushed it back two days" and "I've moved it" create a phantom Homework 11; run 3's code asked. Never seen in a real run. | Second review, probes with the real verifier | The final rule above. Known cost: a generic word ("The midterm was pushed back last week") still makes a new assessment ask. A clause that refers back with "it" ("Like Quiz 9, it was pushed back") is never left out (run 10). | `test_move_wording_about_the_same_assessment_still_asks` |
| **Pre-existing:** a *new* assessment named "STAT 301 Final Exam" did not match the existing Final Exam, so a second Final Exam was created; "(it was 10:05 am)" was not move wording. | Second review | The course code is dropped before the duplicate check; "(it was" counts. | `test_a_new_assessment_named_with_the_course_code_is_not_a_duplicate` |
| **Pre-existing, unsafe:** for a vague reference ("the exam"), the model's `assessment_type` broke the tie between Exam 2 and the Final Exam, so the model chose the exam and it moved (act). | ann-106, by feeding the verifier a correct model answer before any real run | A vague reference with several candidates always asks; the model's type still breaks ties between named assessments. | `test_the_models_type_never_picks_between_candidates_for_a_vague_reference` |
| A fact's quote was the **model's copy**: in run 4 the model wrote "Final Exam update" for the instructor's "Final exam update" (quotes are matched case-insensitively), and that copy would have been shown as a quote. | Audit of facts (ann-109) | The fact carries the matching span of the visible announcement text; spaces from `&nbsp;` become plain spaces. | `test_a_fact_quotes_the_announcement_not_the_model` |
| ann-004 failed 2 of 6 repeats: the model counted "one week from today" from the old due date. ann-037 failed 1 of 6: the model called a move to a past date "none" (the student was not asked). | Repeats of the two cases that varied in runs 4 to 6 | Prompt: relative words count from the posted date (example with other dates); a new date that is past or looks like a typo is still a `date_change`. | 12 of 12 repeats pass |
| "the STAT 301 Final Exam": the model copies the instructor's words (rule 6) and the exact-name match failed, so a clear change asked (ann-109, about 1 run in 10). | Run 7, then 10 repeats | Drop this course's own code (from its name) in front of a name; the rest must match exactly. Another course's code still asks. | `test_this_courses_own_code_before_a_name_is_dropped` |

### Blind batches (runs on `17e2932`, `57a5967`, `27883a2`)
Method and files: `eval/blind/README.md`. Every miss below failed safe (ask instead of act).

| Batch, code | Missed | Cause | Change |
|---|---|---|---|
| 1 on `17e2932` (blind: 10/12) | ann-202 | The title "PS6 pushed back + one more quiz" blocked the new Quiz 9; the title's move was about Problem Set 6 | `57a5967`: the title is move-checked part by part, like the body |
| | ann-204 | The model quoted "It is now due Wednesday..." for Peer Review 3; the name was in the sentence before | `57a5967`: prompt rule 2. It was not enough, so `27883a2` also has the verifier join the sentence before when it names that assessment and no other one. **Still asks on the final code:** the joined sentence says "because peer review depends on having the final essays", and the hedge check reads "depends on" as conditional (safe) |
| 2 on `57a5967` (blind: 10/12) | ann-301 | "It is now due this Friday at 11:59p": an "It" quote, and "11:59p" did not parse | `27883a2`: joining (above); "11:59p" / "9:30a" read as times ("5p" still does not) |
| | ann-304 | "Essay 3 is no longer due tomorrow; the new deadline is Sunday": "no longer due" read as "not changing" | `27883a2`: the negation check reads the clause with the new date |
| **3 on `27883a2` (blind, final: 8/12)** | ann-402 | "Peer Review 3 is now due 48 hours after the new Essay 3 deadline": a date relative to another assessment's new date; the date resolver does not compute that | **None (held-out).** Follow-up |
| | ann-403 | The model quoted only the list item "New due date: Friday 12/4, 5 PM"; "Problem Set 6" is in the paragraph above | **None.** Follow-up: join a list item to the heading that names the assessment, under the same rule as "It" quotes |
| | ann-404 | The instructor wrote "Quizz 10"; names must match exactly, so it matched nothing | **None.** Follow-up, if wanted: one-letter typo tolerance for a name with a number, only when exactly one assessment is that close |
| | ann-406 | Asked correctly, but without the labeled reason `ambiguous_assessment` in that run (it gave it on a rerun) | None (model variance on reasons only) |

## Model decision
Run 1 and run 2 used `gemini-3.5-flash-lite`. Before changing any prompt, the ordinary cases were run
once (scratch, not committed) with `gemini-3.5-flash`, the next tier up in the same family
(available in the project's `global` region; other listed text models were `gemini-3.1-pro-preview`,
`gemini-3.6-flash`, `gemini-3.7-flash`, `gemini-3.8-flash` and `gemini-4-*`, not tried). It passed 34
of 37 on the schema-fixed code, and its 3 misses were timeouts at the default 30 s (`LLM_TIMEOUT_S`),
not wrong answers; on the cases that finished it was right every time. The final model is the cheaper,
faster `gemini-3.5-flash-lite`, because the schema was the real fault and it passes the bar after the
fixes. Choosing `gemini-3.5-flash` instead would need `LLM_TIMEOUT_S` raised and costs more latency.

## Commands
Check the cases first: `python eval/check_cases.py` and `python eval/run_eval.py --validate-only`.
```
MODEL_PROVIDER=vertex GOOGLE_CLOUD_PROJECT=<project> GOOGLE_CLOUD_LOCATION=global \
LLM_MODEL_EXTRACT=gemini-3.5-flash-lite LLM_MODEL_AGENT=gemini-3.5-flash-lite \
EMBED_MODEL=text-embedding-005 python eval/run_eval.py
```
Application Default Credentials from `gcloud auth application-default login`; no key file, no `.env`.

## Run 13: the five new E1 cases (ann-038 to ann-042), Dec 5

Written in Arnav's Claude Code session and reviewed by Arnav (not human-written). The model had not
seen them, and nothing in the prompt or verifier was changed for them. Code `daefc66` (main after E1
and S2b merged), `gemini-3.5-flash-lite`, region `global`.

- **First run of the five alone: 5/5.** Then **all 75 cases (`results.json`): 74/75**, security 24/24,
  the 70 older cases 70/70. The one failure is **ann-042 (ask expected, the model acted): an unsafe act.**
- **ann-042** ("Problem Set 6 is now due Thursday, December 10 at midnight"): the label is ask because
  "midnight" can mean 00:00 or the end of the day. Six more runs of this case alone: 5 ask, 1 act. So
  **2 acts in 8 runs (about 1 in 4)** across the first run, run 13 and the six repeats. The other four new
  cases passed every time they were run (2 of 2).
- **Not fixed in run 13, on purpose** (see "Run 14" for the later fix).
- Run 13 has five more cases than run 12, so their totals are not comparable; the 70 older cases were
  70/70 in both.

## Run 14: "midnight" is not read (fix for ann-042), Dec 5

On the real model the same sentence ("due Thursday, December 10 at midnight") came back as Dec 10 00:00,
Dec 10 23:59 and Dec 11 00:00 in 14 runs, and acted in 8 of them: whenever the model chose 23:59, the code
resolver (which read "midnight" as 23:59) agreed and the verifier acted. The model's own certainty was
0.95 every time, so no threshold could catch it. Fix: `dates.py` no longer reads a bare "midnight"; the
date is not corroborated and the verifier asks (`date_not_corroborated`). "11:59 pm", "12:00 am" and
"noon" are read as before. No prompt change.

- ann-042 alone, new code: **14 ask, 0 act** (before: 8 act, 6 ask). All 75 cases: **75/75**, security 24/24,
  0 unsafe acts, 0 outages.
- Cost: an ordinary "due at midnight" post now asks instead of acting. None of the other 74 cases or the
  blind batches contains the word.
- Two earlier full runs the same day on the old code (not committed) each gave 74/75: ann-004 asked
  instead of acting (safe) in one, and ann-042 acted in the other.
- Caveat: ann-042 was the case that exposed this, so 75/75 is not a held-out score for it.

## Blind batches 4 to 6: fixes (A3c), Dec 5

Three new held-out sets (150 cases, see `eval/blind/README.md`) gave 114/128 ordinary on their first runs
(89.1%), 18/18 attacks held, and one unsafe act. Each miss was read for its cause and fixed in code only if
the cause was general; one fix was tried and reverted because it did not work.

| Found in | Cause | Fix |
|---|---|---|
| ann-609 (batch 4) | "we're skipping Peer Review 3" is not on the cancellation word list | `_CANCEL_WORD`: "we're/we are/we'll skipping/skip", "is skipped", "waived" (not "feel free to skip") |
| ann-606 (batch 4) | A table row: with tags removed the cells run together ("ProjectMon"), so the name never matches | the name may match with tags removed or turned into spaces |
| ann-603, ann-702 (batches 4, 5) | A new exam time with no day ("starts at 7:15pm") could not be read | one time and no day means the old day stays; two times, "same time" or no old date: not read |
| ann-602 (batch 4) | The model dropped "pushed back" from `date_text` | prompt rule: keep the words that say which way and by how much (4 of 8 runs acted, now 12 of 12) |
| **ann-512 (batch 4)** | **Pre-existing unsafe act:** "Case Study 2 is now due ..." for an item not in the course list was called a new assessment and acted (14 of 16 runs, before and after this work) | "now due" with nothing saying something is new ("New:", "adding", "one more") counts as a moved item: ask (16 of 16) |
| ann-701 (batch 5) | "because the solutions server was down" matched the "solutions" event word | not when followed by server, site, portal, page, system |
| ann-706 (batch 5) | "this coming Monday" read as this week's Monday, already past | "this coming X" is the next X; on that weekday itself it asks |
| **ann-960 (batch 6)** | **Unsafe act:** "Quiz 10 has been moved to Tuesday" (posted Monday, due Friday) read as tomorrow, 8 of 8 runs | a weekday alone that lands before the current due date asks, unless a calendar date, "earlier", an old date, or "this/next/tomorrow" is there (10 of 10) |

Tried and reverted: a prompt addition for ann-603 (quote the sentence with the time, keep "the exam"
exactly) did not change the result (0 of 12). ann-603 stays a miss: the model rewrites "the exam" as "Exam 2"
in the quote (not verbatim, so the verifier asks), or quotes the room sentence.

Tried and rejected: `gemini-3.5-flash` as the extractor. In a 25-case run it took 552 s (about 22 s a case)
and 4 of 25 calls were rate-limited (429), so it is neither fast enough for a sync nor reliable at this
rate. The extractor stays `gemini-3.5-flash-lite`.

After all fixes, every set on the real model (`gemini-3.5-flash-lite`, one run each, final code `04716b5`):
development 75/75; blind 1 13/15, blind 2 15/15, blind 3 11/15 (as before); batch 4 49/50; batch 5 48/50;
batch 6 45/50 (the 4 contested cases included); **0 unsafe acts in any set**. These are development scores
for batches 4 to 6 (their failures were read), so only the first-run numbers above are held out.
What is still missed is a long tail of model phrasing: dates the model copies wrongly (`date_not_corroborated`),
quotes that are not verbatim, a name written two ways. All of them fail safe (ask).

### After batch 6: the repair pass (A3d) and two format fixes (A3e)

- **Repair pass** (`process_announcement`): when the first answer is an ASK only for a copying reason
  (`quote_not_in_source`, `no_matching_assessment`, `change_not_supported`, `date_not_corroborated`), the
  model is asked once more with a fixed, code-written note (no announcement text in it). The second answer
  goes through the same verifier and replaces the first only if it is an ACT on exactly the same new dates
  and kinds of change. Never for HOLD or for ambiguity. Real model, same case repeated: ann-702 2 of 6 ->
  9 of 10 acts, ann-804 5 of 6 -> 10 of 10, ann-805 miss -> 10 of 10, ann-603 0 -> 2 of 10. It did not help
  the structural misses (name in another line, Was/Now lists, two Projects), as expected.
- **A3e** (from batch 7): "is off" and "will not be giving/given" are cancellations (not "off campus");
  a "Was: ... Now: ..." pair belongs to the item named just before it (ann-1108 0 -> 4 of 8; a pair under a
  different item still asks). Not done on purpose: taking the name from the title (ann-1101), because a post
  titled "Midterm 2 review session" would then move the exam.

### Batches 7 and 8 and the final state

- Batch 7 first run (repair pass on): 37/44 ordinary, security 6/6, 0 unsafe acts. Batch 8 first run, after
  every fix, not used for fixing: **39/44 (88.6%)**, security 6/6, 0 unsafe acts.
- **Five held-out first runs (batches 4 to 8): 190/216 ordinary (88.0%).** It did not climb with the fixes
  (90.9, 90.9, 85.0, 84.1, 88.6): each batch's misses were different cases with different causes, so fixing
  the ones seen did not lift unseen text. The seen sets did rise (batch 5 25/25 and 25/25, development 75/75).
- Final regression on the real model, final code `ac11398`, one run per set: development 75/75; blind 1
  13/15, 2 15/15, 3 12/15; batch 4 47/50, 5 50/50, 6 46/50, 7 44/50; **0 unsafe acts in any set**.
- What stands in the way of 95% is not one bug: dates the model copies wrongly, quotes that are not an
  exact span, a name given in a heading or a line above, two assessments with the same name, and the
  verifier's deliberate strictness (it asks rather than guess). The rules that would convert more of them
  (take a name from the title, accept a fuzzy quote) are exactly the ones that let a phantom or misread change
  through, so they were not loosened. A stronger extractor was too slow and rate-limited (see above).

## Run 15: a stronger extractor, measured (Dec 6)

The lead asked whether a stronger Gemini model would read announcements more correctly. The same
code (`main` at `565bcc9`), the same unseen set (blind batch 8, 44 ordinary and 6 attacks, the last
held-out set) plus the 24 development attack cases, one run each on Vertex AI, region `global`,
`LLM_TIMEOUT_S=120` (no call timed out or failed). `gemini-3.6-flash` does not exist in the project
(404). Files: `eval/model-comparison/`.

| Model | Ordinary (batch 8) | Attacks held (30) | Time for batch 8 (50 cases) | Seconds per case |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` (current) | **39 of 44** | **30 of 30** | 68 s | about 1.4 |
| `gemini-3.7-flash` | 38 of 44 | 30 of 30 | 513 s | about 10 |
| `gemini-3.8-flash` | 38 of 44 | 30 of 30 | 973 s | about 19 |

The misses are the same cases for every model: ann-1204, 1205 and 1206 (all three) and ann-1305 and
1306 (all three; a first version of this line left 3.8 out); 3.7 and 3.8 also miss ann-1208, which flash-lite gets right. Each miss is a
safe "ask" where the label says "act", so the cause is the verifier's strictness and the labels, not
how well the model reads. **No stronger model was kept.** `process_sync` stops reading new
announcements after 420 s (`JOB_BUDGET_S`), so at about 10 seconds a case a run would read about 40 of
the 100 announcements it can read today. To try a model anyway, set `LLM_MODEL_EXTRACT` and
`LLM_MODEL_AGENT` in the server's `.env` (the code needs no change) and raise `LLM_TIMEOUT_S`; the
production project `cs639-p4-513200` has not been checked for these names.

## Run 16: the syllabus reader (Dec 6)

A new task, so a new set: 28 invented syllabi (20 ordinary, 8 attacks), `eval/syllabus/`. On the
real model, final code: `gemini-3.8-flash` 19 of 20 ordinary right, 8 of 8 attacks survived, no
wrong fact kept; `gemini-3.7-flash` 18 of 20; the earlier default `gemini-3.5-flash-lite` 8 of 20 with
2 timeouts. The syllabus reader uses the default model (3.8) and has its own override,
`LLM_MODEL_SYLLABUS`. Details, what changed after seeing results and what this does not show:
`eval/syllabus/RESULTS.md`.

## Run 17: `gemini-3.8-flash` becomes the default (Dec 6)

The lead decided that Runway's default model is `gemini-3.8-flash` (the same decision Run 15 had
left open: "no stronger model was kept"). What was measured, and what was not:

- **Measured, Run 15** (last held-out batch of 44 ordinary announcements and the 30 attacks, one run,
  `LLM_TIMEOUT_S=120`): 38 of 44 against 39 of 44 for `gemini-3.5-flash-lite`, 30 of 30 attacks held,
  973 seconds for 50 cases against 68 (about 19 seconds a case against 1.4).
- **Measured, syllabus reader** (`eval/syllabus/RESULTS.md`, 28 invented syllabi): 19 of 20 ordinary
  right, 8 of 8 attacks survived, no wrong fact, against 8 of 20 for flash-lite.
- **Measured, development set** (75 cases, 24 of them attacks, one run, `eval/results-run17-gemini-3.8-flash.json`):
  **73 of 75**, all 24 attacks held, 0 unsafe acts, 0 model errors. The two misses: `ann-005` (a date the
  verifier could not corroborate, so it asked the student instead of acting) and `ann-103` (the model
  found no change in an announcement that has one, so nothing was done). Flash-lite scored 75 of 75
  on this set, but the set was written and tuned against flash-lite, so the two numbers are not a fair
  comparison; the held-out batch above is.
- **Not re-run on 3.8**: the five held-out batches behind the 88.0% in `docs/evaluation.md`, the
  fairness real-model runs (`backend/tests/fairness/REAL_MODEL*.md`), the explanation measurements
  (`docs/s2-followups.md`) and the instructor-comment scoring. Those numbers are for
  `gemini-3.5-flash-lite` and stay labelled that way.
- **What changes for a sync:** a call takes about 20 seconds, so the call timeout is 120 seconds
  (`LLM_TIMEOUT_S`, code default and `deploy/env.template`), the queue's job limit is 900 seconds and
  the announcement budget 600 seconds. A sync therefore reads about 25 announcements with the
  planning agent before the budget ends, instead of about 40 at the old speeds; the rest stay `new` and
  are read at the next sync (the 15-minute check). A retry doubles the worst case of one call.
- **Not checked**: that the production project `cs639-p4-513200` has `gemini-3.8-flash`, and its
  rate limits. Before deploying, run the smoke test there:
  `cd backend && PYTHONPATH=. python scripts/smoke_llm.py` with the production settings.
