"""Practice answers remember how much help they had.

Adds two nullable columns to practice_attempts: which try this was on the question (1 or 2) and the help
level (on_own, after_hint, after_solution). Existing rows keep NULL, read as "on their own, first try".

Revision ID: 0008_practice_help
Revises: 0007_family_codes
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "0008_practice_help"
down_revision = "0007_family_codes"
branch_labels = None
depends_on = None


def _columns() -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("practice_attempts")}


def upgrade() -> None:
    have = _columns()
    if "try_number" not in have:
        op.add_column("practice_attempts", sa.Column("try_number", sa.Integer(), nullable=True))
    if "help_level" not in have:
        op.add_column("practice_attempts", sa.Column("help_level", sa.String(20), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("practice_attempts") as batch:
        batch.drop_column("help_level")
        batch.drop_column("try_number")
