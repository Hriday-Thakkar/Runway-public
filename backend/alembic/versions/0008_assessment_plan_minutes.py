"""Study minutes the student chose for an item in Study Buddy

`assessments.plan_minutes` is nullable (None = the planner's own figure, 0 = no study blocks), so
existing rows stay valid and an older image keeps working against the new schema during a deploy.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("assessments", schema=None) as batch_op:
        batch_op.add_column(sa.Column("plan_minutes", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("assessments", schema=None) as batch_op:
        batch_op.drop_column("plan_minutes")
