"""Canvas survey columns: staff, date conflicts, edit detection, drop rules, due sources

The rest of the request in docs/handoff.md ("Request for Ankit: migration 0002") and section 6 of
docs/canvas-ingest-spec.md. All additive: new columns are nullable or have a server default, so
existing rows stay valid.

Not added: `announcements.author_name`. The display name is already `announcements.author`
(migration 0001) and ingest writes it there.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

DUE_SOURCES = "'canvas', 'announcement', 'syllabus', 'student'"
CONFLICT_STATES = "'open', 'chose_announcement', 'chose_canvas', 'resolved_by_canvas'"


def _owner_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
    ]


def _owned_by_course(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["course_id", "user_id"],
        ["courses.id", "courses.user_id"],
        name=op.f(f"fk_{table}_course_id_courses"),
        ondelete="CASCADE",
    )


def _user_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id"], ["users.id"], name=op.f(f"fk_{table}_user_id_users"), ondelete="CASCADE"
    )


def upgrade() -> None:
    with op.batch_alter_table("courses", schema=None) as batch_op:
        batch_op.add_column(sa.Column("time_zone", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column(
                "apply_assignment_group_weights",
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("term_source", sa.String(length=32), nullable=True))

    with op.batch_alter_table("assignment_groups", schema=None) as batch_op:
        batch_op.add_column(sa.Column("rules", sa.JSON(none_as_null=True), nullable=True))

    with op.batch_alter_table("assessments", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("due_source", sa.String(length=16), server_default="canvas", nullable=False)
        )
        batch_op.add_column(
            sa.Column(
                "omit_from_final_grade", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )
        batch_op.add_column(sa.Column("unlock_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("lock_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column("submission_types", sa.JSON(none_as_null=True), nullable=True)
        )
        batch_op.create_check_constraint(
            op.f("ck_assessments_due_source"), f"due_source IN ({DUE_SOURCES})"
        )
    # A date Runway applied from an announcement differs from the one Canvas last reported.
    op.execute(
        "UPDATE assessments SET due_source = 'announcement' "
        "WHERE due_at IS NOT NULL AND canvas_due_at IS NOT NULL AND due_at <> canvas_due_at"
    )

    with op.batch_alter_table("announcements", schema=None) as batch_op:
        batch_op.add_column(sa.Column("author_canvas_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("posted_at_source", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("content_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("previous_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column(
                "is_section_specific", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )
        batch_op.add_column(sa.Column("attachments", sa.JSON(none_as_null=True), nullable=True))
        batch_op.add_column(sa.Column("links", sa.JSON(none_as_null=True), nullable=True))
        batch_op.add_column(
            sa.Column("has_images", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
        batch_op.create_unique_constraint(op.f("uq_announcements_id_user_id"), ["id", "user_id"])

    op.create_table(
        "course_staff",
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("canvas_user_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("role_label", sa.String(length=100), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        *_owner_columns(),
        _owned_by_course("course_staff"),
        _user_fk("course_staff"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_course_staff")),
        sa.UniqueConstraint(
            "course_id", "canvas_user_id", name=op.f("uq_course_staff_course_id_canvas_user_id")
        ),
    )
    with op.batch_alter_table("course_staff", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_course_staff_user_id"), ["user_id"], unique=False)

    op.create_table(
        "course_documents",
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("canvas_key", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=True),
        sa.Column("text", sa.Text().with_variant(mysql.MEDIUMTEXT(), "mysql"), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=True),
        *_owner_columns(),
        _owned_by_course("course_documents"),
        _user_fk("course_documents"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_course_documents")),
        sa.UniqueConstraint(
            "course_id", "canvas_key", name=op.f("uq_course_documents_course_id_canvas_key")
        ),
    )
    with op.batch_alter_table("course_documents", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_course_documents_user_id"), ["user_id"], unique=False)

    op.create_table(
        "external_links",
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=True),
        *_owner_columns(),
        _owned_by_course("external_links"),
        _user_fk("external_links"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_external_links")),
    )
    with op.batch_alter_table("external_links", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_external_links_user_id"), ["user_id"], unique=False)

    op.create_table(
        "date_conflicts",
        sa.Column("assessment_id", sa.Integer(), nullable=False),
        sa.Column("announcement_id", sa.Integer(), nullable=False),
        sa.Column("announcement_due_at", sa.DateTime(), nullable=False),
        sa.Column("canvas_due_at", sa.DateTime(), nullable=True),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("chosen_at", sa.DateTime(), nullable=True),
        *_owner_columns(),
        sa.CheckConstraint(f"state IN ({CONFLICT_STATES})", name=op.f("ck_date_conflicts_state")),
        sa.ForeignKeyConstraint(
            ["announcement_id", "user_id"],
            ["announcements.id", "announcements.user_id"],
            name=op.f("fk_date_conflicts_announcement_id_announcements"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id", "user_id"],
            ["assessments.id", "assessments.user_id"],
            name=op.f("fk_date_conflicts_assessment_id_assessments"),
            ondelete="CASCADE",
        ),
        _user_fk("date_conflicts"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_date_conflicts")),
    )
    with op.batch_alter_table("date_conflicts", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_date_conflicts_user_id"), ["user_id"], unique=False)


def downgrade() -> None:
    # Tables first: date_conflicts depends on the unique constraint added to announcements.
    # Indexes are not dropped on their own: MySQL refuses while a foreign key needs them.
    op.drop_table("date_conflicts")
    op.drop_table("external_links")
    op.drop_table("course_documents")
    op.drop_table("course_staff")

    with op.batch_alter_table("announcements", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("uq_announcements_id_user_id"), type_="unique")
        batch_op.drop_column("has_images")
        batch_op.drop_column("links")
        batch_op.drop_column("attachments")
        batch_op.drop_column("is_section_specific")
        batch_op.drop_column("previous_hash")
        batch_op.drop_column("content_hash")
        batch_op.drop_column("posted_at_source")
        batch_op.drop_column("author_canvas_id")

    with op.batch_alter_table("assessments", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("ck_assessments_due_source"), type_="check")
        batch_op.drop_column("submission_types")
        batch_op.drop_column("lock_at")
        batch_op.drop_column("unlock_at")
        batch_op.drop_column("omit_from_final_grade")
        batch_op.drop_column("due_source")

    with op.batch_alter_table("assignment_groups", schema=None) as batch_op:
        batch_op.drop_column("rules")

    with op.batch_alter_table("courses", schema=None) as batch_op:
        batch_op.drop_column("term_source")
        batch_op.drop_column("apply_assignment_group_weights")
        batch_op.drop_column("time_zone")
