"""Follow-ups on report findings: check, teach, try alone, think back, recheck a week later.

Adds one new table, followups. Nothing existing changes.

Revision ID: 0009_followups
Revises: 0008_practice_help
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "0009_followups"
down_revision = "0008_practice_help"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "followups" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "followups",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("teacher_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("activity_id", sa.String(60), nullable=False),
        sa.Column("concept_id", sa.String(100), nullable=True),
        sa.Column("report_id", sa.String(36), sa.ForeignKey("diagnostic_reports.id", ondelete="SET NULL"), nullable=True),
        sa.Column("stage", sa.String(20), nullable=False, server_default="verify"),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("teach_skipped", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("recheck_item_id", sa.String(20), nullable=True),
        sa.Column("recheck_due_at", sa.DateTime(), nullable=True),
        sa.Column("recheck_early", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("teacher_rubric", sa.JSON(), nullable=True),
        sa.Column("verdict", sa.String(20), nullable=True),
        sa.Column("verdict_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_followups_student_id", "followups", ["student_id"])
    op.create_index("ix_followups_report_id", "followups", ["report_id"])


def downgrade() -> None:
    op.drop_index("ix_followups_report_id", table_name="followups")
    op.drop_index("ix_followups_student_id", table_name="followups")
    op.drop_table("followups")
