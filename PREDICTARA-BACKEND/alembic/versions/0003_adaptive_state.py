"""Adaptive diagnostic state on assessment sessions.

Revision ID: 0003_adaptive_state
Revises: 0002_auth_sessions_reports
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_adaptive_state"
down_revision = "0002_auth_sessions_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("assessment_sessions")}
    if "state" not in cols:
        with op.batch_alter_table("assessment_sessions") as batch:
            batch.add_column(sa.Column("state", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("assessment_sessions") as batch:
        batch.drop_column("state")
