"""Indexes for three columns the app filters on constantly that had none.

assessment_attempts.user_id (dashboards, history, class views, set work), attempt_evidence.attempt_id (answer
review, lessons, analytics) and users.school_id (every staff view is limited to one school). PostgreSQL does not
index foreign keys on its own. Adds indexes only: no table or row changes. On tables of this size each one builds in
well under a second.

Revision ID: 0010_query_indexes
Revises: 0009_followups
Create Date: 2026-12-22
"""
import sqlalchemy as sa
from alembic import op

revision = "0010_query_indexes"
down_revision = "0009_followups"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_assessment_attempts_user_id", "assessment_attempts", "user_id"),
    ("ix_attempt_evidence_attempt_id", "attempt_evidence", "attempt_id"),
    ("ix_users_school_id", "users", "school_id"),
)


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for name, table, column in INDEXES:
        if name not in {ix["name"] for ix in inspector.get_indexes(table)}:
            op.create_index(name, table, [column])


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
