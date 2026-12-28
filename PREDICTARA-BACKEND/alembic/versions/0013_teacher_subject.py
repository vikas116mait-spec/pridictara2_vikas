"""Recognise the single-subject revision already present on some installations.

Assignments are stored on classes. No per-user subject is needed to upgrade
from 0012. Leave any legacy subject column and its values intact in both
directions so this bridge never rewrites an existing roster or account.
"""

revision = "0013_teacher_subject"
down_revision = "0012_teacher_validation"
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
