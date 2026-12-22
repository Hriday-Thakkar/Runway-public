# Explanation runs (S2 follow-ups F1 and F2, Dec 6)

Real-model runs (`gemini-3.5-flash-lite`, Vertex AI, region `global`) of the planning agent's
explanation sentence on five synthetic announcements. Tools: `backend/scripts/measure_explanations.py`
(runs and saves) and `backend/scripts/score_explanations.py` (scores). Synthetic data only. Results
and what they mean: `docs/s2-followups.md`, "Status on Dec 6".

| File | Code | Runs |
|---|---|---|
| `before-run1-30runs.json` | numbers allowed if they exist in a tool result | 30 (three scenarios) |
| `before-run2-50runs.json` | the same | 50 (five scenarios) |
| `after-50runs.json` | no numbers in the sentence | 50 (five scenarios) |

Each row: the scenario, the card's explanation state and text, the agent's final text, and the true
changed and total block counts from the two plan versions. `python backend/scripts/score_explanations.py <file>`
prints the blank and wrong-claim counts.
