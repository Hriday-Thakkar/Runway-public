"""What the syllabus extractor found, per course

`grading_scale` holds the class's own letter-grade cut-offs, `syllabus_context` the weights, dated
assessments and policies, and `syllabus_hash` the hash of the text they came from, so a syllabus is
read again only when it changes. All three are nullable, so existing rows stay valid and an older
image keeps working against the new schema during a deploy.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("courses", schema=None) as batch_op:
        batch_op.add_column(sa.Column("grading_scale", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("syllabus_context", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("syllabus_hash", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("courses", schema=None) as batch_op:
        batch_op.drop_column("syllabus_hash")
        batch_op.drop_column("syllabus_context")
        batch_op.drop_column("grading_scale")
