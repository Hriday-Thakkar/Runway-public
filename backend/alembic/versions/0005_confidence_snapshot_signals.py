"""Confidence snapshots keep every signal, the config version, the sync and the evidence

`docs/confidence-spec.md` section 6 (R16): a snapshot must let an old score be reproduced and
explained. All four columns are nullable, so existing rows stay valid and an older image keeps
working against the new schema during a deploy.

* `config_version`: the version of `app/engines/confidence_config.json` that produced the row.
* `sync_id`: the sync whose arrival caused the recompute (null for a student's slider change).
* `signals`: JSON with each signal's value (null for "no data"), the effective weights, the signals
  dropped, the score before shrinkage, the shrinkage numbers and the target that was used.
* `evidence`: JSON with the instructor-feedback evidence quotes behind signal F.

Existing columns keep their names: `runway_value` is the spec's `ai_confidence` and `value` is the
spec's `planning_confidence` (the model has properties with the spec's names).

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("confidence_snapshots", schema=None) as batch_op:
        batch_op.add_column(sa.Column("config_version", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("sync_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("signals", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("evidence", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("confidence_snapshots", schema=None) as batch_op:
        batch_op.drop_column("evidence")
        batch_op.drop_column("signals")
        batch_op.drop_column("sync_id")
        batch_op.drop_column("config_version")
