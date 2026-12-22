"""Response builders for the read APIs: plain functions from stored rows to the contract shapes
(`frontend/src/data/contract.ts`, docs/api-contract.md section 3.3 to 3.5).

They read rows loaded through `app.models.repo` (always scoped to one user), never call a model
and never do their own grade or confidence maths: grades come from `app.engines.grades` and
confidence from the stored snapshots.
"""
