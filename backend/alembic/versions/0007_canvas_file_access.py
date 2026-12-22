"""Which Canvas files a student lets Runway read, and how large

`users.canvas_files` is `syllabus` (the default: only syllabus files, as before) or `course_files`
(also the class's other files, for revision sets). `users.max_file_mb` is the largest file the
extension may download (2, 5 or 10 MB). Existing students keep the old behaviour.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "canvas_files", sa.String(length=16), nullable=False, server_default="syllabus"
            )
        )
        batch_op.add_column(
            sa.Column("max_file_mb", sa.Integer(), nullable=False, server_default="10")
        )


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("max_file_mb")
        batch_op.drop_column("canvas_files")
