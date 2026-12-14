"""Assessment sessions, parent-student links, report grade/subject, questions without concept FK.

Defensive: inspects the live schema first, because databases adopted at the baseline may have been
created by older code paths (for example SQLite databases where the startup ALTERs silently failed).

Revision ID: 0002_auth_sessions_reports
Revises: 0001_baseline
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_auth_sessions_reports"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _add_missing(table: str, columns: list) -> None:
    existing = _columns(table)
    missing = [c for c in columns if c.name not in existing]
    if missing:
        with op.batch_alter_table(table) as batch:
            for col in missing:
                batch.add_column(col)


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())

    # Columns that the old startup ALTERs were supposed to add.
    _add_missing("users", [sa.Column("password_hash", sa.String(255)), sa.Column("target_goal", sa.String(255))])
    for tbl in ("chapters", "curriculum_records"):
        _add_missing(tbl, [sa.Column("class_level", sa.Integer()), sa.Column("subject", sa.String(100))])
    _add_missing("questions", [sa.Column("chapter_id", sa.String(100)), sa.Column("category", sa.String(60))])
    _add_missing(
        "assessment_attempts",
        [
            sa.Column("diagnostic_mode", sa.String(50)),
            sa.Column("selected_chapter_id", sa.String(100)),
            sa.Column("selected_concept_id", sa.String(100)),
            sa.Column("learning_difficulty_note", sa.Text()),
            sa.Column("is_reassessment", sa.Boolean()),
        ],
    )

    # New columns.
    _add_missing("assessment_attempts", [sa.Column("session_id", sa.String(36))])
    _add_missing("diagnostic_reports", [sa.Column("grade_level", sa.Integer()), sa.Column("subject", sa.String(100))])

    # Questions may target CIG concepts, which are not rows in `concepts`: drop the foreign key.
    if bind.dialect.name == "postgresql":
        for fk in sa.inspect(bind).get_foreign_keys("questions"):
            if fk.get("referred_table") == "concepts" and fk.get("name"):
                op.drop_constraint(fk["name"], "questions", type_="foreignkey")
    # (SQLite does not enforce foreign keys by default, so nothing to do there.)

    if "parent_student_links" not in tables:
        op.create_table(
            "parent_student_links",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("parent_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("student_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("created_at", sa.DateTime()),
            sa.UniqueConstraint("parent_id", "student_id", name="uq_parent_student"),
        )
    if "assessment_sessions" not in tables:
        op.create_table(
            "assessment_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
            sa.Column("kind", sa.String(30)),
            sa.Column("mode", sa.String(50)),
            sa.Column("grade_level", sa.Integer()),
            sa.Column("subject", sa.String(100)),
            sa.Column("chapter_id", sa.String(100)),
            sa.Column("concept_id", sa.String(100)),
            sa.Column("questions", sa.JSON()),
            sa.Column("status", sa.String(20)),
            sa.Column("created_at", sa.DateTime()),
            sa.Column("submitted_at", sa.DateTime()),
        )

    indexes = {
        "diagnostic_reports": [("ix_diagnostic_reports_student_id", ["student_id"])],
        "questions": [("ix_questions_concept_id", ["concept_id"])],
        "assessment_attempts": [("ix_assessment_attempts_session_id", ["session_id"])],
    }
    for table, wanted in indexes.items():
        existing = {ix["name"] for ix in sa.inspect(bind).get_indexes(table)}
        for name, cols in wanted:
            if name not in existing:
                op.create_index(name, table, cols)

    # Legacy SHA-256 password hashes cannot be verified; clear them so admins can reset these accounts.
    op.execute(sa.text("UPDATE users SET password_hash = NULL WHERE password_hash IS NOT NULL AND password_hash NOT LIKE '$2%'"))


def downgrade() -> None:
    op.drop_index("ix_assessment_attempts_session_id", "assessment_attempts")
    op.drop_index("ix_questions_concept_id", "questions")
    op.drop_index("ix_diagnostic_reports_student_id", "diagnostic_reports")
    op.drop_table("assessment_sessions")
    op.drop_table("parent_student_links")
    with op.batch_alter_table("diagnostic_reports") as batch:
        batch.drop_column("subject")
        batch.drop_column("grade_level")
    with op.batch_alter_table("assessment_attempts") as batch:
        batch.drop_column("session_id")
