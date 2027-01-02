"""Keep model proposals separate from approvals and link delayed checks to their source."""
import sqlalchemy as sa
from alembic import op

revision = "0016_learning_evidence"
down_revision = "0015_platform_schools"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("diagnostic_reports", sa.Column("reasoning", sa.JSON(), nullable=True))
    op.create_table("skill_proposals",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("scope", sa.String(36), nullable=False),
        sa.Column("question_id", sa.String(100), nullable=False),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_skill_proposals_scope", "skill_proposals", ["scope"])
    op.create_table("retention_checks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_id", sa.String(36), sa.ForeignKey("diagnostic_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("day", sa.Integer(), nullable=False),
        sa.Column("due_at", sa.DateTime(), nullable=False),
        sa.Column("session_id", sa.String(36), unique=True),
        sa.Column("result_id", sa.String(36)),
        sa.Column("comparison", sa.JSON()),
        sa.UniqueConstraint("source_id", "day", name="uq_check_day"))


def downgrade():
    op.drop_table("retention_checks")
    op.drop_table("skill_proposals")
    op.drop_column("diagnostic_reports", "reasoning")
