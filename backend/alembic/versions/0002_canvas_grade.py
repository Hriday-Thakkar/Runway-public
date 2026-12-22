"""courses: Canvas's own current grade

The first of the additive columns asked for in docs/handoff.md "Request for Ankit: migration 0002"
(item 2: `canvas_current_score`, `canvas_current_grade`). The rest of that request goes in the next
migration.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("courses", schema=None) as batch_op:
        batch_op.add_column(sa.Column("canvas_current_score", sa.Double(), nullable=True))
        batch_op.add_column(sa.Column("canvas_current_grade", sa.String(length=32), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("courses", schema=None) as batch_op:
        batch_op.drop_column("canvas_current_grade")
        batch_op.drop_column("canvas_current_score")
