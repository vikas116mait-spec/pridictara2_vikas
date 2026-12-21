"""Classes, class members, assignments, parent messages and contact channels.

Only new tables: nothing existing is changed.

Revision ID: 0006_classes_messages
Revises: 0005_llm_usage_cache
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op

revision = "0006_classes_messages"
down_revision = "0005_llm_usage_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "classes" not in tables:
        op.create_table(
            "classes",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("school_id", sa.String(36), sa.ForeignKey("schools.id", ondelete="CASCADE"), nullable=True),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("grade_level", sa.Integer()),
            sa.Column("subject", sa.String(100)),
            sa.Column("teacher_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("join_code", sa.String(12), nullable=False, unique=True),
            sa.Column("created_at", sa.DateTime()),
        )
        op.create_index("ix_classes_school_id", "classes", ["school_id"])
        op.create_index("ix_classes_teacher_id", "classes", ["teacher_id"])
    if "class_members" not in tables:
        op.create_table(
            "class_members",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("class_id", sa.String(36), sa.ForeignKey("classes.id", ondelete="CASCADE"), nullable=False),
            sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime()),
            sa.UniqueConstraint("class_id", "student_id", name="uq_class_student"),
        )
        op.create_index("ix_class_members_class_id", "class_members", ["class_id"])
        op.create_index("ix_class_members_student_id", "class_members", ["student_id"])
    if "assignments" not in tables:
        op.create_table(
            "assignments",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("class_id", sa.String(36), sa.ForeignKey("classes.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("chapter_id", sa.String(100)),
            sa.Column("concept_id", sa.String(100)),
            sa.Column("note", sa.Text()),
            sa.Column("due_at", sa.DateTime()),
            sa.Column("created_at", sa.DateTime()),
        )
        op.create_index("ix_assignments_class_id", "assignments", ["class_id"])
    if "messages" not in tables:
        op.create_table(
            "messages",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sender_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("sender_name", sa.String(255), nullable=False),
            sa.Column("sender_role", sa.String(50), nullable=False),
            sa.Column("kind", sa.String(20)),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("delivery", sa.JSON()),
            sa.Column("created_at", sa.DateTime()),
        )
        op.create_index("ix_messages_student_id", "messages", ["student_id"])
        op.create_index("ix_messages_created_at", "messages", ["created_at"])
    if "message_reads" not in tables:
        op.create_table(
            "message_reads",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("last_read_at", sa.DateTime()),
            sa.UniqueConstraint("user_id", "student_id", name="uq_message_read"),
        )
        op.create_index("ix_message_reads_user_id", "message_reads", ["user_id"])
    if "contact_channels" not in tables:
        op.create_table(
            "contact_channels",
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("whatsapp_number", sa.String(20)),
            sa.Column("whatsapp_opt_in", sa.Boolean()),
            sa.Column("updated_at", sa.DateTime()),
        )


def downgrade() -> None:
    for table in ("contact_channels", "message_reads", "messages", "assignments", "class_members", "classes"):
        op.drop_table(table)
