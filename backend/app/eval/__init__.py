"""Evaluation harness for the announcement pipeline (task A4).

- `loader`: reads and validates `eval/cases.jsonl` and `eval/fixtures/contexts.json`.
- `scoring`: pure functions that turn an `Outcome` into a pass/fail result.
- `runner`: runs cases through the pipeline with an injectable `process_fn`.

The command line entry point is `eval/run_eval.py`. See `eval/HARNESS.md`.
"""
