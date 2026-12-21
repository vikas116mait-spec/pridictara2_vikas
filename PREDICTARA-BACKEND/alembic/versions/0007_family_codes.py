"""Family codes: one per student, for parents to link themselves.

Only a new table: nothing existing is changed.

Revision ID: 0007_family_codes
Revises: 0006_classes_messages
Create Date: 2026-12-21
"""
import sqlalchemy as sa
from alembic import op

revision = "0007_family_codes"
down_revision = "0006_classes_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "family_codes" in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.create_table(
        "family_codes",
        sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("code", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_index("ix_family_codes_code", "family_codes", ["code"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_family_codes_code", table_name="family_codes")
    op.drop_table("family_codes")
