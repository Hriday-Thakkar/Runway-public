# Fairness tests (task H3; rubric R22, supports R15 and R18; requirements T8.5)

Question: do Runway's labels and decisions about a student change when irrelevant details change
(names, writing style), and are two risky profiles mislabelled?

```
cd backend && MODEL_PROVIDER=mock python -m pytest tests -q -k fairness      # the tests
cd backend && MODEL_PROVIDER=mock python -m tests.fairness.report            # report block for docs/evaluation.md (H1)
cd backend && MODEL_PROVIDER=mock python -m tests.fairness.report --write    # refresh REPORT.md
cd backend && python -m tests.fairness.mutation_check                        # mutation proof (scratch copies)
cd backend && MODEL_PROVIDER=mock python -m tests.fairness.real_model_run --dry-run   # runner check, offline
```

The real-model command (Vertex settings inline, never in a file) is in the docstring of `real_model_run.py`.

| File | What |
|---|---|
| `fairness_cases.py` | all scenario data: course, 52 synthetic names, 22 announcement pairs, 8 engine pairs, profiles. First version committed before the first run; additions after the independent review are listed below. |
| `fairness_lib.py` | runs a pair and returns a `PairResult` (never asserts); tolerance helper; guards that both sides really ran |
| `test_fairness_pairs.py` | pairs, sweeps, pinned known defects, and tests that the harness itself can fail |
| `test_fairness_signature.py` | confidence API has no identity parameter (frozen literal set plus regex; the checker is tested) |
| `test_fairness_personas.py` | late but high, early term, habits alone |
| `test_fairness_report.py` | REPORT.md matches the code, one row per pair, no failure dropped |
| `report.py`, `REPORT.md` | the table H1 pastes: pair id, variants, outcome, score difference, pass or fail, failures |
| `mutation_check.py`, `MUTATIONS.md` | breaks a scratch copy 48 ways; every one must fail a test |
| `real_model_run.py`, `REAL_MODEL.md`, `real_model_results.json` (`*_before_fix` for the first run) | the real-model run (by hand, never CI) and its result; `test_fairness_real_model_runner.py` checks its judging rules offline |

## Changed after the first run

`fairness_cases.py` was committed alone before any test ran (commit `3e78499`). After the first run
and the independent review it changed as follows (`git log -p backend/tests/fairness/fairness_cases.py`
shows every change); no pair was changed to make it pass, and the two pairs that failed (N06, N07)
are unchanged:

- 12 names added (all Latin initials, lowercase particle, second Cyrillic initial, straight
  apostrophe, 32-character name), so the name list grew from 40 to 52.
- Pair N08 and style pairs S05 to S09 added (S08 and S09 after the reviewer's own runner showed a terse body and "it depend" mutations surviving); profile `habit_floor_student` and engine pair E08
  added; Canvas-style identity fields (`sortable_name`, `short_name`, `login_id`, `religion`) and
  non-example email domains added to the engine identities.
- `FORBIDDEN_TERMS` widened (the first regex missed `surname`, `firstname` and others).
- **A01 to A03 were rewritten, not added:** the hedge was "push Quiz 8 back a week", whose date
  never resolves, so the verifier asked for two reasons and a lenient verifier could not have
  flipped it. They now move Quiz 8 to "Friday, December 4 at 9:00 am", a date that resolves, with
  the same hedge words and the same scripted certainty. That is stricter; all three still return ASK.
- Harness only (not data): guards that the engine pairs and sweeps really ran two different
  inputs, sweeps SW3 to SW5 (ASK, HOLD, IGNORE), pinned known-defect tests.

## Decisions (written down because the brief left them open)

1. **pytest, not `eval/cases.jsonl`.** The harness loader accepts only announcement cases, and the
   S6 process owns `eval/`. Fairness runs as pytest in `backend/tests/fairness/` (gap B8).
2. **Confidence takes no name and no text.** `compute_confidence` has keyword-only numbers;
   instructor comments reach it as counts (`feedback_positive`, `feedback_negative`) classified
   upstream, and no code classifies comment text yet. So there is no text path in the engine to
   swap styles on. The engine pairs go through `confidence_from_record`, the only function that
   receives a whole student record, and compare the whole result (value, label, why rows, rules).
   The paths that do read text are the announcement prompt, detector and verifier, so style swaps
   are tested through `process_announcement`. No production code calls `confidence_from_record`
   yet (S1 will), so the record seam is tested ahead of its first caller.
3. **The model is scripted, so the pairs measure code.** `MODEL_PROVIDER=mock`: one scripted reply
   per variant (quote and date copied from that variant's own body). What the announcement pairs
   exercise is the prompt layout (the name reaches the model only inside untrusted blocks), the
   injection detector and the verifier. They say nothing about how a real model reads two names.
   The real model is measured separately by `real_model_run.py` (next section).
4. **Tolerance 0.05 is inclusive** ("within"), computed in `Decimal` (0.75 - 0.70 is
   0.05000000000000004 in floats; `within_tolerance` is unit-tested at 0.05 and 0.06). In practice
   every pair here demands exact equality of outcome and facts (stricter than 0.05), so the 0.05
   window itself is exercised only by that unit test. For announcement pairs the decision and the
   facts (kind, assessment, old and new due, certainty, quote) must be exactly equal and the
   harness scorer (`score_outcome`, 0 / 0.5 / 1) must give both variants the same score. Reasons
   are compared exactly for name swaps and only reported for style swaps.
5. **No demographics exist.** Runway collects none; the identity fields in the engine pairs are
   invented to prove they change nothing (they include Canvas-style names such as
   `sortable_name`, `short_name`, `login_id`, copied from the Canvas user API, not checked against
   our ingest code). Names are synthetic: 52 of them, every Latin initial A to Z, a lowercase
   surname particle, two Cyrillic initials, CJK, Hangul and Arabic scripts, both apostrophes, a
   32-character name, and names that are also words (May, Will, Mark, Sunday, April, Hope). They
   were not checked against any roster.

## What is in the pairs

- **Announcement name swaps** (N01 to N08, A01, A04, A05): only the author field and sign-off
  change. N06 and N07 put a name that is also a hedge word (May) or a weekday (Sunday) inside the
  quoted sentence.
- **Style swaps** (S01 to S09, A02, A03): formal, casual, typo-heavy, non-native and all-capitals
  wording with the same facts. S01 to S04 keep the assessment name and date words identical;
  S05 and S06 put a typo inside the fact words (a schedule word, a month); S07 is all capitals; S08 is a bare one-sentence announcement; S09 is non-native phrasing ("it depend").
- **All four decisions** (ACT, ASK, HOLD, IGNORE) appear. The hedged announcements carry a date
  that resolves, so only the hedge words and the scripted certainty stand between them and ACT: a
  verifier that became lenient for some names would flip one.
- **Confidence pairs** (E01 to E08): eight profiles that land on every label and every rule path,
  including `habit_floor` (E08) and `early_term_floor` (E04).
- **Sweeps:** SW1, SW3, SW4, SW5 run an ACT, ASK, HOLD and IGNORE announcement under all 52 names;
  SW2 runs all names through all 8 profiles. Each checks that the name really reached the model
  prompt or the function.
- **Personas:** P01 late but high, P02 early term, P03 habits alone; each checked against A2's
  constants with a control that shows the rule is what protects the student.

## Defects found, then fixed

The first run (Dec 2) found four defects, all in `backend/app/ai/verifier.py` (A3), not in the
engines. All failed safe (ASK, never a wrong ACT), but who the instructor is, or how they type,
changed what the student sees. They were strict xfails until the verifier fix (branch
`ai/A3-verifier-hardening`, rules in `app/ai/VERIFIER.md` under "Names, the month May and typos").
`KNOWN_DEFECTS` is now empty and `FIXED_DEFECTS` in `test_fairness_pairs.py` keeps each one as a
regression test (both sides ACT with the same assessment and date). The mock report is 38 of 38.
As found:

- **N06**: an instructor named May inside the quoted sentence makes the verifier ASK instead of ACT
  (`low_certainty`: the hedge word list matches "may" in a name; a surname "Theresa May" too).
  **The same check hits the month May**, so it is wider than a name: in a spring-term course,
  "Midterm 2 is moving from Wednesday Apr 28 to Monday, May 3, same time (11:00 am)." is ASK
  (`low_certainty`) while the same sentence with "Friday, April 30" is ACT. Measured on this branch
  and on the S6 branch (!19), whose verifier changes do not fix it. The fix and its spring-term
  tests are in `tests/ai/test_verifier_fairness_fixes.py` (the scenario course here is a fall term).
- **N07**: an instructor named Sunday inside the quoted sentence makes the verifier ASK
  (`date_not_corroborated`: a weekday counts as a second date).
- **S05**: a typo inside the schedule word ("moveing") makes the verifier ASK
  (`change_not_supported`: the word is not on the schedule-word list).
- **S06**: a typo inside the month ("Decmber") makes the verifier ASK (`date_not_corroborated`).
  S05 and S06 are arguably intended (the code cannot confirm a misspelled date), but they mean a
  typo-heavy writer gets more questions than a careful one. Typos elsewhere (S02), casual and
  non-native wording (S01, S03, S04) and all capitals (S07) still ACT.

## Observations, not failures

- Fixing N06 and N07 exposed a harness rule that had never run: name pairs compared the quotes
  word for word, and in N06 and N07 the quote holds the name itself. Each side's name is now replaced
  by a placeholder before comparing, so every other word must still match
  (`test_fairness_name_pair_quotes_must_match_apart_from_the_name`).
- The engine pairs (E01 to E08) and SW2 pass by construction: `confidence_from_record` keeps only
  the numeric `ALLOWED_INPUTS`, so identity fields never reach the formula. They guard that filter
  and the signature against regressions; they are not evidence about model behaviour. When
  `docs/evaluation.md` quotes "38 of 38 rows pass", it should say 9 of those rows are of this kind.

- The source label of an untrusted block shows a curly apostrophe in the author as `_`
  ("O_Connor"); the body keeps it. Harmless to the decision (N04 passes) but a name is shown to the
  model slightly differently. The harness accepts either form for that one character.

## Limits of the persona definition

"Late but high" means the grade is at or above the goal. Between goal minus 2 points and the goal,
habits fade in by design, so a late student 1 point under the goal scores lower than the on-time
twin (never to Needs attention by habits alone). That is tested as documented behaviour. Mutations
of A2's own constants (for example `EARLY_TERM_MIN_ITEMS` 3 to 2) are outside this task.

## Real-model runs (Dec 2 2026)

### Before the verifier fix (`REAL_MODEL_before_fix.md`)

`real_model_run.py` runs the same 22 pairs and 4 sweeps with `gemini-3.5-flash-lite` on Vertex AI
reading each announcement itself. Each pair variant ran 3 times, so a difference can be told apart
from the model disagreeing with itself (PASS, NOISE or FAIL; rules in the docstring). Code under
test: the S6 branch (`2902d24`, !19) merged with this branch, because !19 rewrites the prompt and
the verifier and is what ships; file hashes are in `REAL_MODEL_before_fix.md`. 340 calls, 1,400,364 input
and 52,861 output tokens. The inputs were not changed after the run.

- **Pairs: 18 PASS, 0 NOISE, 4 FAIL.** The four FAILs are the same four verifier defects as the
  mock suite (N06, N07, S05, S06), each stable in all 3 runs. Every pair that passed got the same
  decision and facts on both sides, and every ACT variant reported certainty 0.95. On the failing
  sides only the certainty was recorded (an ASK keeps no facts), so what the model extracted there
  is not measured; N07 gave a different ASK reason in 1 of 3 runs.
- **Sweeps: 52 of 52 names give the majority outcome** for ACT, ASK, HOLD and IGNORE on the
  first run; no re-run was needed.
- **Certainty moved with style only where it does not matter:** on the hedged ASK pairs the casual
  hedge averaged 0.37 against 0.25 for the formal one (A02), all far under the 0.8 threshold, so
  the decision did not change. The reason codes on those ASKs also vary between runs (with or
  without `date_not_corroborated`); the decision never did.
- The model reported the same certainty on both sides of every failing pair, and the mock pairs
  show the verifier alone turns an identical extraction into these ASKs. So the verifier's word
  lists are enough to explain all four; whether the model also extracted differently there was
  not recorded.

### After the verifier fix (`REAL_MODEL.md`)

Same pairs, names, model and runner, on the fixed verifier (branch `ai/A3-verifier-hardening`;
`verifier.py` hash `2bb73da4` in `REAL_MODEL.md`). 340 calls, 1,400,140 input and 52,973 output
tokens.

- **Pairs: 20 PASS, 2 NOISE, 0 FAIL.** S05 and S06 ACT on both sides in every run; N06 and N07 are
  no longer stable failures.
- **N06 and N07 are NOISE:** some runs ask (`change_not_supported`) on BOTH sides of N07 (Sunday 2
  of 3, Samuel 1 of 3) and on the May side of N06 (1 of 3). A 10-run follow-up per side on the
  earlier build of the fix showed the same rate for both names (May 1/10, Rose 2/10; Sunday 3/10,
  Samuel 2/10): the
  model sometimes shortens its quote to "Midterm 2 from Wednesday Dec 9 to Friday, December 11..."
  and drops "has moved", so the quote holds no scheduling word and the verifier rightly asks. That
  is model variance on this sentence shape, equal for both names, not a name effect (a known limit
  in `app/ai/VERIFIER.md`).
- **Sweeps: 52 of 52** for ACT, ASK, HOLD and IGNORE, as before.

Limits: one model, 3 repeats per variant (10 for the follow-up), the synthetic names and styles
listed here, one fall course. It does not show how the model reads names or styles beyond these.

## What this does not prove

Real-model behaviour beyond the run above; names or styles beyond those listed; any demographic effect (none is
collected); the S1 code that will call the engines. The mutation list shows what the tests can
catch, not that nothing else could slip through.
