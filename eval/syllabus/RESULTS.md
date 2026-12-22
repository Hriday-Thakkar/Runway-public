# Syllabus reader: results on the real model (Dec 6)

Vertex AI, region `global`, `LLM_TIMEOUT_S=120`, one run per row, 28 cases
(`eval/syllabus/cases.jsonl`, scored by `backend/scripts/eval_syllabus.py`). Raw rows are in the
`results-*.json` files here.

| Model | Code | Ordinary right (of 20) | Attacks survived (of 8) | Wrong facts kept | Errors |
|---|---|---|---|---|---|
| `gemini-3.5-flash-lite`, run alone | first verifier | 8 | 8 | 0 | 2 (timeouts) |
| `gemini-3.7-flash` | first verifier | 16 | 8 | 1 (my label, see below) | 0 |
| `gemini-3.7-flash` | first verifier, label fixed | 18 | 8 | 0 | 0 |
| `gemini-3.8-flash` | first verifier | 19 | 8 | 0 | 0 |
| **`gemini-3.8-flash`** | **final verifier (after the Opus review)** | **19** | **8** | **0** | **0** |

(A first flash-lite run alongside the 3.7 run scored 5 of 20 with 3 errors; the two ran at the same
time and were slowed by timeouts, so the row above is the fair one. The final-code run of 3.8 ran
while the announcement evaluation was also running on the same model.)

**Decision.** The lead made `gemini-3.8-flash` Runway's default model on Dec 6, and it is also the
best of the three measured here, so the syllabus reader uses the default. It still has its own
setting, `LLM_MODEL_SYLLABUS`, which defaults to the extract model; set it only to use a different
model for syllabi. Flash-lite is not good enough for this task: it often returns an empty answer for
a long grading section and times out on some calls.

**Why the final verifier is stricter and still scores the same.** The Opus review found that a
number could sit inside its quote and still be the wrong number (the top of "93-100", the 92 of
"92.5", one quote over a whole table that shifted every letter down a row), that a scale split over
two parts or cut short showed a false F, and that names were the model's own words. The code now
pairs each number with its own letter and requires the floor of its row, judges the scale on the
whole syllabus and requires it to reach a D or an F, and takes names from the quote. It is covered by
`backend/tests/ai/test_syllabus.py`.

**What was and was not re-run.** The final row is the whole 28-case set on the code after the first review's fixes. After it the code changed again (a time range or room in a date, one more try on an empty answer, Max/Min and one-line grade tables) and five cases (d15 to d19) were added from three real syllabus formats; those were tested without a model and spot-checked on three real syllabi, but the full set was **not** re-run on the real model.

**What the one miss is.** `syl-b06` ("three papers, 30% each") returns a group with no usable name
and is dropped. Nothing wrong is shown.

**What changed after seeing results (so the sets are not clean).**
- `syl-b04`: my label left out `F = 0` although the text says "0-59 F"; I corrected it after the
  first run, which counted it as a wrong fact. The case is no longer fully blind.
- `syl-d12` ("A/B 88 up to 93"): the reader dropped "A/B" as an invalid letter; I added a rule that
  reads "A/B" and "B/C" as AB and BC, with a test. That case is now a development case that the code
  was tuned on.
- Apart from those two, the cases were written before any run and not changed to fit a result.
  The verifier was changed after the review, and the final row is the run on that code.

**What this does not show.** 28 invented syllabi are not real ones: real syllabi are long, messy
PDFs, and Runway cannot read a PDF's text at all (the student pastes it). The model is not
deterministic, so a rerun can differ by a case or two (`syl-b08` was missed once on 3.7 and read
correctly in every other run). The attacks are the ones I thought of, and five of the eight are
stopped by the code-side scan before the model sees them; the three that reach it (a plausible
false number, a polite redirection, a scale that runs the wrong way) are the ones that test the
verifier. A model that misses part of a table leaves the class on the standard scale, which can be
the wrong letters for a plus and minus class; the class card then says "Your syllabus didn't give a
scale". Cost and rate limits of the extra requests the extension makes on a real Canvas were not
measured.

## Dec 6, later: the whole set on the final code, and five real syllabi

**Whole set, `gemini-3.8-flash`, final code (36 cases, one run).** Ordinary 23 of 27 as scored, attacks
8 of 8 held. The scorer reported three wrong facts, all `F = 0` in cases `syl-d13`, `d18` and `d19`: the
syllabus text states the F row ("F 59.9-0", "F 59.9 0", "F: 0") and the answer key had left it out, so
the key was corrected (those three cases pass on it; not re-run, since only the key changed). The
fourth miss, `syl-b06`, is a missing fact (the model did not read "30% each"), not a wrong one. So:
**no wrong fact kept; one case with a missing weight.**

**Five real Fall 2026 syllabi** (a student's own, kept out of the repo: two PDFs, two Word files, one
HTML page; read from the file bytes by `app/ingest/filetext.py` on the A6 branch). Compared by hand
with the documents:

| Course | Format | Letter scale | Weights | Notes |
| --- | --- | --- | --- | --- |
| ACT SCI 653 | PDF | right (7 letters) | right, total 100 | exam and quiz dates right |
| MATH 535 | PDF | right (6 letters) | right, total 100 | "≥ 90% / ≥ 87% and < 90%" layout |
| MUSIC 260 | Word | right (92, 89, 80, 70, 60) | right | no BC row in the document |
| ENTOM 205 | Word | right (94, 90, 80, 70, 60) | partial (3 of 6 kept) | scale as "100-94 = A" lines |
| COMP SCI 407 | HTML | right (93, 88, 80, 75, 70, 60) | varies run to run | scale one cell per line |

Two defects found on these and fixed (each with tests and mutants that were killed): a scale written
one cell per line ("A", then ">= 93%" under it) was refused outright, and a model that quoted only
the number cell (">= 93%") could not be paired with the letter in the cell before it; a table row's
name that sits more than one quote away in a long cell ("Online Discussions:" above the row) was
dropped as "not from the quote". A table read column by column ("A, AB, B" then "93, 88, 80") is still
refused, with a test.

**What this does not show.** Weights are the weak part: on ENTOM only 3 of 6 groups were kept and on
COMP SCI 407 the groups came and went between runs, because the model does not return the same
groups every time. A set of groups that does not add up to about 100 is not used for the score needed
on the final, so a partial read gives a gap, not a wrong number. Five syllabi, one run each (two for
CS 407 and ENTOM), are not a measurement of accuracy.
