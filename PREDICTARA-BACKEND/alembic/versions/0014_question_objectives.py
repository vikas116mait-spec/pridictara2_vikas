"""Optional teacher tags. Existing bank items retain their original content and approval."""
import sqlalchemy as sa
from alembic import op

revision = "0014_question_objectives"
down_revision = "0013_teacher_subject"
branch_labels = None
depends_on = None


def upgrade():
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("questions")}
    for name, kind in (("bloom_level", sa.String(20)), ("learning_objective", sa.Text())):
        if name not in existing:
            op.add_column("questions", sa.Column(name, kind, nullable=True))


def downgrade():
    op.drop_column("questions", "learning_objective")
    op.drop_column("questions", "bloom_level")
