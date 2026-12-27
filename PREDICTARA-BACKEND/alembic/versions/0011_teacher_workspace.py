"""Optional class summaries, targeted assignments and combined skill checks."""
import sqlalchemy as sa
from alembic import op

revision = "0011_teacher_workspace"
down_revision = "0010_query_indexes"
branch_labels = None
depends_on = None

COLUMNS = [
    ("classes", "weekly_since", sa.DateTime()),
    ("assignments", "recipient_ids", sa.JSON()),
    ("assignments", "chapter_ids", sa.JSON()),
    ("assessment_attempts", "chapter_ids", sa.JSON()),
]


def upgrade():
    for table, name, kind in COLUMNS:
        if name not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}:
            op.add_column(table, sa.Column(name, kind, nullable=True))


def downgrade():
    for table, name, _ in reversed(COLUMNS):
        op.drop_column(table, name)
