"""sharing: shares, view_log and supporter_notes (the supporter side of B2)

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shares",
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("supporter_id", sa.Integer(), nullable=True),
        sa.Column("invite_email", sa.String(length=254), nullable=True),
        sa.Column("relationship", sa.String(length=16), nullable=False),
        sa.Column("scopes", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("invite_token_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "relationship IN ('Parent', 'Advisor', 'Tutor')", name=op.f("ck_shares_relationship")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'revoked')", name=op.f("ck_shares_status")
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["users.id"],
            name=op.f("fk_shares_student_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supporter_id"],
            ["users.id"],
            name=op.f("fk_shares_supporter_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shares")),
        sa.UniqueConstraint("invite_token_hash", name=op.f("uq_shares_invite_token_hash")),
    )
    with op.batch_alter_table("shares", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_shares_student_id"), ["student_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_shares_supporter_id"), ["supporter_id"], unique=False)

    op.create_table(
        "supporter_notes",
        sa.Column("share_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["share_id"],
            ["shares.id"],
            name=op.f("fk_supporter_notes_share_id_shares"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supporter_notes")),
    )
    with op.batch_alter_table("supporter_notes", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_supporter_notes_share_id"), ["share_id"], unique=False)

    op.create_table(
        "view_log",
        sa.Column("share_id", sa.Integer(), nullable=False),
        sa.Column("event", sa.String(length=16), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "event IN ('viewed', 'accepted', 'revoked')", name=op.f("ck_view_log_event")
        ),
        sa.ForeignKeyConstraint(
            ["share_id"],
            ["shares.id"],
            name=op.f("fk_view_log_share_id_shares"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_view_log")),
    )
    with op.batch_alter_table("view_log", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_view_log_share_id"), ["share_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("view_log", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_view_log_share_id"))

    op.drop_table("view_log")
    with op.batch_alter_table("supporter_notes", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_supporter_notes_share_id"))

    op.drop_table("supporter_notes")
    with op.batch_alter_table("shares", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_shares_supporter_id"))
        batch_op.drop_index(batch_op.f("ix_shares_student_id"))

    op.drop_table("shares")
