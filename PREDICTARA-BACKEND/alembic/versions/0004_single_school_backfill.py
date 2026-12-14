"""Assign users without a school to the only school, when exactly one exists.

Users created before school scoping have school_id NULL, which hides them from school-scoped staff.
Multi-school databases are left untouched: there an admin must assign users explicitly.

Revision ID: 0004_single_school_backfill
Revises: 0003_adaptive_state
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_single_school_backfill"
down_revision = "0003_adaptive_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    schools = bind.execute(sa.text("SELECT id FROM schools")).fetchall()
    if len(schools) == 1:
        bind.execute(sa.text("UPDATE users SET school_id = :sid WHERE school_id IS NULL"), {"sid": schools[0][0]})


def downgrade() -> None:
    # Not reversible: we cannot tell which users were unassigned before.
    pass
