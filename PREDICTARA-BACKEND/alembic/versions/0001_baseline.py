"""Baseline: the schema as it existed before Alembic (create_all + startup ALTERs).

Existing databases are stamped at this revision automatically (see app/core/migrate.py).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-13
"""
import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "schools",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("code", sa.String(50), nullable=False, unique=True),
        sa.Column("moderator_enabled_default", sa.Boolean()),
        sa.Column("moderator_sla_days", sa.Integer()),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("school_id", sa.String(36), sa.ForeignKey("schools.id"), nullable=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("grade_level", sa.Integer()),
        sa.Column("section", sa.String(255)),
        sa.Column("target_goal", sa.String(255)),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_table(
        "concepts",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("code", sa.String(60), nullable=False, unique=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("grade_level", sa.Integer()),
        sa.Column("subject", sa.String(100)),
        sa.Column("domain", sa.String(100)),
        sa.Column("description", sa.Text()),
        sa.Column("prerequisites", sa.JSON()),
        sa.Column("downstream_impact", sa.JSON()),
        sa.Column("mastery_threshold", sa.Float()),
    )
    op.create_table(
        "questions",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("concept_id", sa.String(100), sa.ForeignKey("concepts.id"), nullable=False),
        sa.Column("concept_name", sa.String(255), nullable=False),
        sa.Column("chapter_id", sa.String(100)),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("difficulty", sa.String(20)),
        sa.Column("category", sa.String(60)),
        sa.Column("benchmark_seconds", sa.Integer()),
        sa.Column("options", sa.JSON()),
        sa.Column("solution_steps", sa.JSON()),
    )
    op.create_table(
        "assessment_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("assessment_id", sa.String(100)),
        sa.Column("diagnostic_mode", sa.String(50)),
        sa.Column("selected_chapter_id", sa.String(100)),
        sa.Column("selected_concept_id", sa.String(100)),
        sa.Column("learning_difficulty_note", sa.Text()),
        sa.Column("is_reassessment", sa.Boolean()),
        sa.Column("status", sa.String(50)),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("completed_at", sa.DateTime()),
        sa.Column("total_time_spent_seconds", sa.Integer()),
    )
    op.create_table(
        "attempt_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("assessment_attempts.id"), nullable=False),
        sa.Column("question_id", sa.String(100), nullable=False),
        sa.Column("concept_id", sa.String(100), nullable=False),
        sa.Column("selected_option_id", sa.String(100), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("time_spent_seconds", sa.Integer(), nullable=False),
        sa.Column("answer_changes", sa.Integer()),
        sa.Column("rough_work_image_base64", sa.Text()),
        sa.Column("ocr_raw_transcription", sa.Text()),
    )
    op.create_table(
        "diagnostic_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("assessment_attempts.id"), nullable=False, unique=True),
        sa.Column("student_id", sa.String(36)),
        sa.Column("student_name", sa.String(255)),
        sa.Column("evidence_summary", sa.JSON()),
        sa.Column("diagnoses_matrix", sa.JSON()),
        sa.Column("weak_concepts", sa.JSON()),
        sa.Column("prerequisite_gaps", sa.JSON()),
        sa.Column("risk_prediction", sa.JSON()),
        sa.Column("prescription", sa.JSON()),
        sa.Column("recovery_path", sa.JSON()),
        sa.Column("learning_delivery", sa.JSON()),
        sa.Column("learning_impact", sa.JSON()),
        sa.Column("student_report", sa.Text()),
        sa.Column("parent_report", sa.Text()),
        sa.Column("teacher_report", sa.Text()),
        sa.Column("admin_summary", sa.Text()),
        sa.Column("moderator_status", sa.String(50)),
        sa.Column("teacher_remarks", sa.Text()),
        sa.Column("dispatched_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_table(
        "chapters",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("prefix", sa.String(20), nullable=False),
        sa.Column("domain", sa.String(100), nullable=False),
        sa.Column("pages", sa.Integer()),
        sa.Column("class_level", sa.Integer(), index=True),
        sa.Column("subject", sa.String(100), index=True),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_table(
        "curriculum_records",
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("record_type", sa.String(50), nullable=False, index=True),
        sa.Column("chapter_id", sa.String(100), index=True),
        sa.Column("prefix", sa.String(50), index=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("source_or_target", sa.Text(), index=True),
        sa.Column("relation", sa.Text()),
        sa.Column("evidence_or_trigger", sa.Text()),
        sa.Column("intervention_or_followup", sa.Text()),
        sa.Column("domain", sa.Text()),
        sa.Column("class_level", sa.Integer()),
        sa.Column("subject", sa.Text()),
        sa.Column("status", sa.Text()),
        sa.Column("verified_by", sa.String(255)),
        sa.Column("verified_at", sa.DateTime()),
        sa.Column("verification_notes", sa.Text()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_table(
        "module_completions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("module_id", sa.String(100), nullable=False, index=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("concept_id", sa.String(100), nullable=False, index=True),
        sa.Column("status", sa.String(30)),
        sa.Column("progress_percent", sa.Integer()),
        sa.Column("completed_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    op.create_table(
        "practice_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("module_id", sa.String(100), nullable=False, index=True),
        sa.Column("concept_id", sa.String(100), nullable=False, index=True),
        sa.Column("question_id", sa.String(100), nullable=False),
        sa.Column("difficulty", sa.String(20)),
        sa.Column("selected_option_id", sa.String(100), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("is_first_attempt", sa.Boolean()),
        sa.Column("time_spent_seconds", sa.Integer()),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_table(
        "teacher_interventions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("teacher_id", sa.String(36)),
        sa.Column("teacher_name", sa.String(255)),
        sa.Column("student_id", sa.String(36), nullable=False, index=True),
        sa.Column("student_name", sa.String(255), nullable=False),
        sa.Column("concept_id", sa.String(100), nullable=False, index=True),
        sa.Column("report_id", sa.String(36)),
        sa.Column("recommended_module_id", sa.String(100)),
        sa.Column("observation", sa.Text(), nullable=False),
        sa.Column("action_taken", sa.Text()),
        sa.Column("mastery_before", sa.Float()),
        sa.Column("mastery_after", sa.Float()),
        sa.Column("created_at", sa.DateTime()),
    )


def downgrade() -> None:
    for table in (
        "teacher_interventions", "practice_attempts", "module_completions", "curriculum_records", "chapters",
        "diagnostic_reports", "attempt_evidence", "assessment_attempts", "questions", "concepts", "users", "schools",
    ):
        op.drop_table(table)
