"""Migrating a database created by the old code (create_all, no Alembic history)."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LEGACY_SETUP = """
import os
from sqlalchemy import create_engine, text
from alembic import command
from app.core.migrate import alembic_config
# Build the pre-Alembic schema, then remove the migration history so it looks like an old create_all DB.
command.upgrade(alembic_config(), "0001_baseline")
engine = create_engine(os.environ["DATABASE_URL"])
with engine.begin() as c:
    c.execute(text("DROP TABLE alembic_version"))
    c.execute(text("INSERT INTO users (id, email, full_name, role, password_hash) VALUES "
                   "('u1', 'old@example.com', 'Old', 'STUDENT', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')"))
"""

UPGRADE = """
from app.core.migrate import run_migrations
run_migrations()
"""


def _run(code, db_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}", "JWT_SECRET": "x" * 40, "LOG_LEVEL": "WARNING"}
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, check=True, capture_output=True)


def test_legacy_database_is_adopted_and_upgraded(tmp_path):
    db_path = tmp_path / "legacy.db"
    _run(LEGACY_SETUP, db_path)
    _run(UPGRADE, db_path)

    con = sqlite3.connect(db_path)
    assert "teacher_validation" in {c[1] for c in con.execute("PRAGMA table_info(diagnostic_reports)")}
    assert {"bloom_level", "learning_objective"} <= {c[1] for c in con.execute("PRAGMA table_info(questions)")}
    assert con.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0016_learning_evidence"
    indexes = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"ix_assessment_attempts_user_id", "ix_attempt_evidence_attempt_id", "ix_users_school_id"} <= indexes
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"assessment_sessions", "parent_student_links", "classes", "class_members", "assignments", "messages",
            "message_reads", "contact_channels", "family_codes", "retention_checks", "skill_proposals"} <= tables
    assert {"try_number", "help_level"} <= {r[1] for r in con.execute("PRAGMA table_info(practice_attempts)")}
    cols = {r[1] for r in con.execute("PRAGMA table_info(diagnostic_reports)")}
    assert {"grade_level", "subject", "reasoning"} <= cols
    # Legacy unsalted hash cleared so the account must be reset.
    assert con.execute("SELECT password_hash FROM users WHERE id='u1'").fetchone()[0] is None
    con.close()

    # Running again is a no-op.
    _run(UPGRADE, db_path)


def test_single_school_backfill(tmp_path):
    db_path = tmp_path / "legacy2.db"
    _run(LEGACY_SETUP, db_path)
    con = sqlite3.connect(db_path)
    con.execute("INSERT INTO schools (id, name, code) VALUES ('s1', 'Only School', 'ONLY')")
    con.commit()
    con.close()
    _run(UPGRADE, db_path)
    con = sqlite3.connect(db_path)
    assert con.execute("SELECT school_id FROM users WHERE id='u1'").fetchone()[0] == "s1"
    con.close()


def test_subject_revision_preserves_existing_roster_and_legacy_data(tmp_path):
    db_path = tmp_path / "subject.db"
    _run("""
from alembic import command
from app.core.migrate import alembic_config
command.upgrade(alembic_config(), "0012_teacher_validation")
""", db_path)
    with sqlite3.connect(db_path) as con:
        con.executescript("""
        INSERT INTO users (id, full_name, email, role) VALUES
            ('t', 'Teacher', 't@example.org', 'TEACHER'), ('s', 'Student', 's@example.org', 'STUDENT');
        INSERT INTO classes (id, name, grade_level, subject, teacher_id, join_code)
            VALUES ('c', 'Grade 6', 6, 'Science', 't', 'TEST99');
        INSERT INTO class_members (id, class_id, student_id) VALUES ('m', 'c', 's');
        """)
    _run(UPGRADE, db_path)
    with sqlite3.connect(db_path) as con:
        assert con.execute("SELECT version_num FROM alembic_version").fetchone() == ("0016_learning_evidence",)
        # Simulate an installation that already carries a legacy value.
        con.execute("ALTER TABLE users ADD COLUMN teacher_subject TEXT")
        con.execute("UPDATE users SET teacher_subject = 'Mathematics' WHERE id = 't'")
    _run(UPGRADE, db_path)
    with sqlite3.connect(db_path) as con:
        assert con.execute("SELECT teacher_subject FROM users WHERE id = 't'").fetchone() == ("Mathematics",)
        assert con.execute("SELECT teacher_id, subject, student_id FROM classes JOIN class_members "
                           "ON class_members.class_id = classes.id").fetchall() == [("t", "Science", "s")]
