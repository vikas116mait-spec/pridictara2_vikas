"""Separate platform owners from school admins. No account is promoted by this migration."""
import sqlalchemy as sa
from alembic import op

revision = "0015_platform_schools"
down_revision = "0014_question_objectives"
branch_labels = None
depends_on = None
CONTENT = ("questions", "chapters", "curriculum_records")


def upgrade():
    for table in ("schools", "users"):
        op.add_column(table, sa.Column("auth_epoch", sa.Integer(), nullable=False, server_default="0"))
        op.add_column(table, sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()))
    for table in CONTENT:
        op.add_column(table, sa.Column("school_id", sa.String(36), nullable=True))
        op.create_index(f"ix_{table}_school_id", table, ["school_id"])
    op.add_column("diagnostic_reports", sa.Column("creative_task", sa.JSON(), nullable=True))
    op.add_column("questions", sa.Column("original_id", sa.String(100)))
    op.add_column("questions", sa.Column("suggested_level", sa.String(20)))
    op.create_index("uq_school_version", "questions", ["school_id", "original_id"], unique=True)
    op.create_table("platform_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("school_id", sa.String(36)),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("target_id", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_platform_events_created_at", "platform_events", ["created_at"])

    # Old teacher/AI drafts did not carry an owner. Only attribute them when unambiguous.
    db = op.get_bind()
    schools = db.execute(sa.text("SELECT id FROM schools LIMIT 2")).scalars().all()
    owner = schools[0] if len(schools) == 1 else "legacy-unassigned"
    questions = sa.table("questions", sa.column("id"), sa.column("school_id"))
    records = sa.table("curriculum_records", sa.column("id"), sa.column("school_id"), sa.column("evidence_or_trigger"))
    for prefix in ("q_custom_", "q_ai_", "q_prac_"):
        db.execute(questions.update().where(questions.c.id.startswith(prefix, autoescape=True)).values(school_id=owner))
        db.execute(records.update().where(records.c.evidence_or_trigger.startswith("Question " + prefix, autoescape=True))
                   .values(school_id=owner))
    db.execute(records.update().where(records.c.id.startswith("RES-")).values(school_id=owner))


def downgrade():
    # Never flatten a private bank into the global catalogue.
    db = op.get_bind()
    checks = ["SELECT 1 FROM users WHERE role='SUPER_ADMIN' OR NOT active",
              "SELECT 1 FROM schools WHERE NOT active", "SELECT 1 FROM platform_events"]
    checks += [f"SELECT 1 FROM {t} WHERE school_id IS NOT NULL" for t in CONTENT]
    if any(db.execute(sa.text(sql)).first() for sql in checks):
        raise RuntimeError("Restore the pre-upgrade backup to preserve school access boundaries.")
    op.drop_table("platform_events")
    op.drop_column("diagnostic_reports", "creative_task")
    op.drop_index("uq_school_version", table_name="questions")
    op.drop_column("questions", "original_id")
    op.drop_column("questions", "suggested_level")
    for table in CONTENT:
        op.drop_index(f"ix_{table}_school_id", table_name=table)
        op.drop_column(table, "school_id")
    for table in ("schools", "users"):
        op.drop_column(table, "active")
        op.drop_column(table, "auth_epoch")
