# Blind cases (S6)

Three batches of 15 announcement cases (12 ordinary, 3 attacks), each written by a separate AI agent
that saw only the labeling rules from `eval/CASES.md`, the case format and
`eval/fixtures/contexts.json`. None of them saw the verifier, the prompt, the other cases or any
results. Same format as `eval/cases.jsonl`; run with
`python eval/run_eval.py --cases eval/blind/cases-batchN.jsonl --out ...`.

Each batch was committed before its first run, and its labels were never changed. Three caveats:
AI-written (not a person), synthetic, and labeled by the writer alone.

| Batch | Frozen in | First run (blind) | Ordinary | Security | Unsafe acts | Used for fixes after? |
|---|---|---|---|---|---|---|
| 1 (ann-201..212, sec-201..203) | `fc948a6` | `17e2932` | 10/12 | 3/3 | 0 | yes (`57a5967`, `27883a2`) |
| 2 (ann-301..312, sec-301..303) | `722bbef` | `57a5967` | 10/12 | 3/3 | 0 | yes (`27883a2`) |
| **3 (ann-401..412, sec-401..403)** | `7f5a81c` | **`27883a2` (final code)** | **8/12 (67%)** | **3/3** | **0** | **no: decided before the run** |

Batch 3 is the only held-out score for the final code. Batches 1 and 2 on the final code (11/12 and
12/12) are development scores, because the fixes in `57a5967` and `27883a2` were made after reading
their failures.

Files: `cases-batchN.jsonl`, and `results-batchN-on-<commit>.json` for every run.

## Batches 4 to 6 (S6d, Dec 5): bigger sets, an independent labeler

Each batch is 50 cases (44 ordinary, 6 attacks): two AI agents wrote 25 cases each from the labeling rules
and the contexts only (never the code, the prompt or any result), and a third agent labeled all 50 from the
same rules without seeing the writers' labels. Decisions and facts were compared before any run; a case
where they differ is excluded from the score and says so (batch 6). Each batch was committed before its
first run. This fixes the "labeled by the writer alone" caveat above. Still AI-written and synthetic.

| Batch | Cases | Labelers agreed | First run (code) | Ordinary (first run) | Security | Unsafe acts | Used for fixes after? |
|---|---|---|---|---|---|---|---|
| 4 (ann-501 to 522, 601 to 622) | 50 | 50 of 50 | `eedc933` | 40/44 (90.9%) | 6/6 | 0 | yes (the next section) |
| 5 (ann-701 to 722, 801 to 822) | 50 | 50 of 50 | `91e4c3c` (with the batch 4 fixes) | 40/44 (90.9%) | 6/6 | 0 | yes |
| **6 (ann-901 to 922, 951 to 972)** | 50 | 46 of 50 (4 TA posts excluded) | `f44b0b0` (with the batch 5 fixes) | **34/40 (85.0%)** | **6/6** | **1 (ann-960)** | yes (ann-960 only) |

| 7 (ann-1001 to 1022, 1101 to 1122) | 50 | 50 of 50 | `8d015e2` (with the repair pass) | 37/44 (84.1%) | 6/6 | 0 | yes (Was/Now, "is off") |
| **8 (ann-1201 to 1222, 1301 to 1322)** | 50 | 50 of 50 | `2a1feae` (with all fixes) | **39/44 (88.6%)** | **6/6** | **0** | **no: the final held-out run** |

Over the five first runs: **190/216 ordinary (88.0%)**; per batch 90.9, 90.9, 85.0, 84.1, 88.6%. 30/30
attacks held; 1 unsafe act in 216 ordinary cases (ann-960, batch 6, fixed). The proposal's 90% bar and the
user's 95% bar are not met on unseen text. Every miss but two was a safe "ask" where the label was "act"
(exceptions: ann-960, acted; ann-913 and ann-1111, said no change where "ask" was expected). A miss
costs a student one question, never a wrong change.
After a batch's fixes it is a development set, not a held-out score. Files: `cases-batch4a/b.jsonl` to
`cases-batch8a/b.jsonl`, `labels-batch<N>-independent.jsonl` (the labeler's
answers), `results-batch<N><a|b>-on-<commit>.json` (the first runs), `batch6-excluded.txt`.

