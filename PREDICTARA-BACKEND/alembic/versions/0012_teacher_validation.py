"""Optional, staff-only teacher judgement recorded before revealing model results."""
import sqlalchemy as sa
from alembic import op

revision = "0012_teacher_validation"
down_revision = "0011_teacher_workspace"
branch_labels = None
depends_on = None


def upgrade():
    if "teacher_validation" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("diagnostic_reports")}:
        op.add_column("diagnostic_reports", sa.Column("teacher_validation", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("diagnostic_reports", "teacher_validation")
