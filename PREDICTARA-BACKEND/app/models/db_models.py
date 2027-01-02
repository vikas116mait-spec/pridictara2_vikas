import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base, utcnow


def generate_uuid():
    return str(uuid.uuid4())


ROLES = ("STUDENT", "TEACHER", "PARENT", "ADMIN", "SUPER_ADMIN")


class PlatformEventDB(Base):
    __tablename__ = "platform_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    actor_id = Column(String(36), nullable=False)
    school_id = Column(String(36))
    action = Column(String(80), nullable=False)
    target_id = Column(String(100), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)


class SchoolDB(Base):
    __tablename__ = "schools"
    active = Column(Boolean, nullable=False, default=True)
    auth_epoch = Column(Integer, nullable=False, default=0)

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    code = Column(String(50), unique=True, nullable=False)
    moderator_enabled_default = Column(Boolean, default=True)
    moderator_sla_days = Column(Integer, default=3)
    created_at = Column(DateTime, default=utcnow)

    users = relationship("UserDB", back_populates="school", cascade="all, delete-orphan")


class UserDB(Base):
    __tablename__ = "users"
    active = Column(Boolean, nullable=False, default=True)
    auth_epoch = Column(Integer, nullable=False, default=0)

    id = Column(String(36), primary_key=True, default=generate_uuid)
    school_id = Column(String(36), ForeignKey("schools.id"), nullable=True, index=True)
    email = Column(String(255), unique=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False)  # 'STUDENT' | 'TEACHER' | 'ADMIN' | 'PARENT'
    password_hash = Column(String(255), nullable=True)
    grade_level = Column(Integer, default=6)
    section = Column(String(255), default="A")
    target_goal = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=utcnow)

    school = relationship("SchoolDB", back_populates="users")
    attempts = relationship("AssessmentAttemptDB", back_populates="user", cascade="all, delete-orphan")


class ParentStudentLinkDB(Base):
    """Links a PARENT account to the STUDENT accounts whose reports it may view."""

    __tablename__ = "parent_student_links"
    __table_args__ = (UniqueConstraint("parent_id", "student_id", name="uq_parent_student"),)

    id = Column(String(36), primary_key=True, default=generate_uuid)
    parent_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=utcnow)


class ConceptDB(Base):
    __tablename__ = "concepts"

    id = Column(String(100), primary_key=True)  # e.g. 'equivalent_fractions'
    code = Column(String(60), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    grade_level = Column(Integer, default=6)
    subject = Column(String(100), default="Mathematics")
    domain = Column(String(100), default="Number Systems")
    description = Column(Text, nullable=True)
    prerequisites = Column(JSON, default=list)
    downstream_impact = Column(JSON, default=list)
    mastery_threshold = Column(Float, default=0.75)


class QuestionDB(Base):
    __tablename__ = "questions"
    school_id = Column(String(36), index=True)

    id = Column(String(100), primary_key=True)
    # Not a foreign key: questions may target seed concepts or CIG curriculum concepts.
    concept_id = Column(String(100), nullable=False, index=True)
    concept_name = Column(String(255), nullable=False)
    chapter_id = Column(String(100), nullable=True)
    title = Column(String(255), nullable=False)
    prompt = Column(Text, nullable=False)
    difficulty = Column(String(20), default="medium")
    category = Column(String(60), default="concept_application")
    original_id = Column(String(100))
    suggested_level = Column(String(20))
    bloom_level = Column(String(20), nullable=True)
    learning_objective = Column(Text, nullable=True)
    benchmark_seconds = Column(Integer, default=120)
    options = Column(JSON, default=list)  # option objects including is_correct and error taxonomy
    solution_steps = Column(JSON, default=list)


class AssessmentSessionDB(Base):
    """A question set issued to a student. Holds the answer key so grading happens on the server."""

    __tablename__ = "assessment_sessions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(30), default="diagnostic")  # 'diagnostic' | 'adaptive' | 'reassessment'
    mode = Column(String(50), default="chapter")
    grade_level = Column(Integer, default=6)
    subject = Column(String(100), default="Mathematics")
    chapter_id = Column(String(100), nullable=True)
    concept_id = Column(String(100), nullable=True)
    questions = Column(JSON, default=list)  # full question objects, including answers
    # Adaptive sessions: served question, answers so far and current difficulty target.
    state = Column(JSON, nullable=True)
    status = Column(String(20), default="open")  # 'open' | 'submitted'
    created_at = Column(DateTime, default=utcnow)
    submitted_at = Column(DateTime, nullable=True)


class AssessmentAttemptDB(Base):
    __tablename__ = "assessment_attempts"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    session_id = Column(String(36), nullable=True, index=True)
    assessment_id = Column(String(100), default="diag_class6_math_01")
    diagnostic_mode = Column(String(50), default="chapter")
    chapter_ids = Column(JSON, nullable=True)
    selected_chapter_id = Column(String(100), nullable=True)
    selected_concept_id = Column(String(100), nullable=True)
    learning_difficulty_note = Column(Text, nullable=True)
    is_reassessment = Column(Boolean, default=False)
    status = Column(String(50), default="COMPLETED")
    started_at = Column(DateTime, default=utcnow)
    completed_at = Column(DateTime, default=utcnow)
    total_time_spent_seconds = Column(Integer, default=0)

    user = relationship("UserDB", back_populates="attempts")
    evidence = relationship("AttemptEvidenceDB", back_populates="attempt", cascade="all, delete-orphan")
    report = relationship("DiagnosticReportDB", back_populates="attempt", uselist=False, cascade="all, delete-orphan")


class AttemptEvidenceDB(Base):
    __tablename__ = "attempt_evidence"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    attempt_id = Column(String(36), ForeignKey("assessment_attempts.id"), nullable=False, index=True)
    question_id = Column(String(100), nullable=False)
    concept_id = Column(String(100), nullable=False)
    selected_option_id = Column(String(100), nullable=False)
    is_correct = Column(Boolean, nullable=False)
    time_spent_seconds = Column(Integer, nullable=False)
    answer_changes = Column(Integer, default=0)
    rough_work_image_base64 = Column(Text, nullable=True)
    ocr_raw_transcription = Column(Text, nullable=True)

    attempt = relationship("AssessmentAttemptDB", back_populates="evidence")


class DiagnosticReportDB(Base):
    __tablename__ = "diagnostic_reports"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    attempt_id = Column(String(36), ForeignKey("assessment_attempts.id"), unique=True, nullable=False)
    student_id = Column(String(36), nullable=True, index=True)
    student_name = Column(String(255), default="Student")
    grade_level = Column(Integer, nullable=True)
    subject = Column(String(100), nullable=True)

    # 10-stage pipeline outputs
    evidence_summary = Column(JSON, default=dict)
    diagnoses_matrix = Column(JSON, default=list)
    weak_concepts = Column(JSON, default=list)  # concept ids
    prerequisite_gaps = Column(JSON, default=list)  # concept ids
    risk_prediction = Column(JSON, default=dict)
    prescription = Column(JSON, default=list)
    recovery_path = Column(JSON, default=list)
    learning_delivery = Column(JSON, default=list)
    learning_impact = Column(JSON, default=list)

    # Reports (generated by Gemini Flash or the deterministic fallback)
    student_report = Column(Text, nullable=True)
    parent_report = Column(Text, nullable=True)
    teacher_report = Column(Text, nullable=True)
    admin_summary = Column(Text, nullable=True)

    # Moderator workflow (PRD Section 5)
    moderator_status = Column(String(50), default="PENDING_REVIEW")  # 'PENDING_REVIEW' | 'APPROVED' | 'AUTO_DISPATCHED'
    creative_task = Column(JSON(none_as_null=True), nullable=True)
    reasoning = Column(JSON(none_as_null=True), nullable=True)
    teacher_validation = Column(JSON(none_as_null=True), nullable=True)
    teacher_remarks = Column(Text, nullable=True)
    dispatched_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)

    attempt = relationship("AssessmentAttemptDB", back_populates="report")


# =============================================================
# CURRICULUM INTELLIGENCE GRAPH (CIG)
# =============================================================
class ChapterDB(Base):
    __tablename__ = "chapters"
    school_id = Column(String(36), index=True)

    id = Column(String(50), primary_key=True)  # e.g. 'CH01_PAT'
    number = Column(Integer, nullable=False)
    name = Column(String(255), nullable=False)
    prefix = Column(String(20), nullable=False)
    domain = Column(String(100), nullable=False)
    pages = Column(Integer, default=20)
    class_level = Column(Integer, default=6, index=True)
    subject = Column(String(100), default="Mathematics", index=True)
    created_at = Column(DateTime, default=utcnow)


class CurriculumRecordDB(Base):
    __tablename__ = "curriculum_records"
    school_id = Column(String(36), index=True)

    id = Column(String(100), primary_key=True)  # e.g. 'PAT-01', 'PAT-01__PAT-02'
    record_type = Column(String(50), nullable=False, index=True)  # concept|edge|misconception|assessment|intervention|mastery_rule
    chapter_id = Column(String(100), nullable=True, index=True)
    prefix = Column(String(50), nullable=True, index=True)
    name = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    source_or_target = Column(Text, nullable=True, index=True)
    relation = Column(Text, nullable=True)
    evidence_or_trigger = Column(Text, nullable=True)
    intervention_or_followup = Column(Text, nullable=True)
    domain = Column(Text, nullable=True)
    class_level = Column(Integer, default=6)
    subject = Column(Text, default="Mathematics")
    status = Column(Text, default="draft")  # 'verified' | 'needs_revision' | 'draft'
    verified_by = Column(String(255), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    verification_notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow)


# =============================================================
# LEARNING MODULES, PRACTICE ATTEMPTS & TEACHER INTERVENTIONS
# =============================================================
class ModuleCompletionDB(Base):
    __tablename__ = "module_completions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    module_id = Column(String(100), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    concept_id = Column(String(100), nullable=False, index=True)
    status = Column(String(30), default="in_progress")  # 'pending' | 'in_progress' | 'completed'
    progress_percent = Column(Integer, default=0)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow)


class PracticeAttemptDB(Base):
    __tablename__ = "practice_attempts"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    module_id = Column(String(100), nullable=False, index=True)
    concept_id = Column(String(100), nullable=False, index=True)
    question_id = Column(String(100), nullable=False)
    difficulty = Column(String(20), default="medium")
    selected_option_id = Column(String(100), nullable=False)
    is_correct = Column(Boolean, nullable=False)
    is_first_attempt = Column(Boolean, default=True)
    time_spent_seconds = Column(Integer, default=30)
    # 1 = first try at the question in this go, 2 = the retry after a hint. NULL on older rows.
    try_number = Column(Integer, nullable=True)
    # on_own | after_hint | after_solution (a fresh question after seeing a worked solution). NULL = on_own.
    help_level = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=utcnow)


class TeacherInterventionDB(Base):
    __tablename__ = "teacher_interventions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    teacher_id = Column(String(36), nullable=True)
    teacher_name = Column(String(255), default="Faculty")
    student_id = Column(String(36), nullable=False, index=True)
    student_name = Column(String(255), nullable=False)
    concept_id = Column(String(100), nullable=False, index=True)
    report_id = Column(String(36), nullable=True)
    recommended_module_id = Column(String(100), nullable=True)
    observation = Column(Text, nullable=False)
    action_taken = Column(Text, nullable=True)
    mastery_before = Column(Float, nullable=True)
    mastery_after = Column(Float, nullable=True)
    created_at = Column(DateTime, default=utcnow)


# =============================================================
# LLM USAGE LOG & RESPONSE CACHE
# =============================================================
class LLMCallDB(Base):
    """One row per Gemini request (or cache hit), for shared quotas and usage reporting."""

    __tablename__ = "llm_calls"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    purpose = Column(String(40), nullable=False, index=True)  # 'report' | 'tutor' | 'ocr' | 'test'
    status = Column(String(20), nullable=False)  # 'ok' | 'error' | 'cache_hit' | 'fallback'
    model = Column(String(80), nullable=True)
    prompt_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    thinking_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    images = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow, index=True)


class LLMCacheDB(Base):
    """Reusable LLM output. Keys never contain personal data (student names are substituted after generation)."""

    __tablename__ = "llm_cache"

    key = Column(String(64), primary_key=True)  # sha256 of purpose + normalised inputs
    purpose = Column(String(40), nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    hits = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=False, index=True)


# =============================================================
# CLASSES, ASSIGNMENTS & PARENT MESSAGES
# =============================================================
class ClassDB(Base):
    """A class or section (for example 6-A Mathematics) with its teacher and students."""

    __tablename__ = "classes"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    school_id = Column(String(36), ForeignKey("schools.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String(100), nullable=False)
    grade_level = Column(Integer, default=6)
    subject = Column(String(100), default="Mathematics")
    teacher_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    weekly_since = Column(DateTime, nullable=True)
    # Students type this to join the class themselves.
    join_code = Column(String(12), unique=True, nullable=False)
    created_at = Column(DateTime, default=utcnow)


class ClassMemberDB(Base):
    __tablename__ = "class_members"
    __table_args__ = (UniqueConstraint("class_id", "student_id", name="uq_class_student"),)

    id = Column(String(36), primary_key=True, default=generate_uuid)
    class_id = Column(String(36), ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=utcnow)


class AssignmentDB(Base):
    """Work a teacher sets for a class: a skill check on a chapter or topic, or a lesson on one topic."""

    __tablename__ = "assignments"

    recipient_ids = Column(JSON, nullable=True)  # None means the entire current roster
    chapter_ids = Column(JSON, nullable=True)

    id = Column(String(36), primary_key=True, default=generate_uuid)
    class_id = Column(String(36), ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(200), nullable=False)
    kind = Column(String(20), nullable=False)  # 'skill_check' | 'lesson'
    chapter_id = Column(String(100), nullable=True)
    concept_id = Column(String(100), nullable=True)
    note = Column(Text, nullable=True)
    due_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)


class MessageDB(Base):
    """
    One message in the conversation about a student between the student's parents and school staff.
    kind: 'note' (staff to parents), 'progress' (progress update), 'reply' (parent to school).
    """

    __tablename__ = "messages"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sender_name = Column(String(255), nullable=False)
    sender_role = Column(String(50), nullable=False)
    kind = Column(String(20), default="note")
    body = Column(Text, nullable=False)
    # Outside delivery per channel, e.g. {"whatsapp": "off"} or {"whatsapp": {"<parent id>": "sent"}}.
    delivery = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utcnow, index=True)


class MessageReadDB(Base):
    """When a reader last opened the conversation about a student (for unread counts)."""

    __tablename__ = "message_reads"
    __table_args__ = (UniqueConstraint("user_id", "student_id", name="uq_message_read"),)

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    last_read_at = Column(DateTime, default=utcnow)


class ContactChannelDB(Base):
    """A parent's choice of outside updates. WhatsApp delivery is coded but off until the school enables it."""

    __tablename__ = "contact_channels"

    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    whatsapp_number = Column(String(20), nullable=True)
    whatsapp_opt_in = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=utcnow)


class FamilyCodeDB(Base):
    """A student's family code: a parent who types it is linked to the student (self sign-up or an existing account)."""

    __tablename__ = "family_codes"

    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    code = Column(String(12), nullable=False, unique=True, index=True)
    created_at = Column(DateTime, default=utcnow)


class FollowupDB(Base):
    """
    One student's follow-up on a report finding (see services/activities.py): check, teach, try alone, think back,
    and a recheck a week later. The teacher records whether the check confirmed the finding and can change the rubric.
    stage: verify | teach | apply | reflect | recheck | done. verdict: confirmed | revised | dismissed.
    """

    __tablename__ = "followups"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    student_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    teacher_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    activity_id = Column(String(60), nullable=False)
    concept_id = Column(String(100), nullable=True)
    report_id = Column(String(36), ForeignKey("diagnostic_reports.id", ondelete="SET NULL"), nullable=True, index=True)
    stage = Column(String(20), nullable=False, default="verify")
    answers = Column(JSON, nullable=False, default=dict)
    teach_skipped = Column(Boolean, nullable=False, default=False)
    recheck_item_id = Column(String(20), nullable=True)
    recheck_due_at = Column(DateTime, nullable=True)
    recheck_early = Column(Boolean, nullable=False, default=False)
    teacher_rubric = Column(JSON, nullable=True)
    verdict = Column(String(20), nullable=True)
    verdict_note = Column(Text, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    completed_at = Column(DateTime, nullable=True)


class SkillProposalDB(Base):
    __tablename__ = "skill_proposals"
    id = Column(String(64), primary_key=True)
    scope = Column(String(36), nullable=False, index=True)
    question_id = Column(String(100), nullable=False)
    level = Column(String(20), nullable=False)
    objective = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class RetentionCheckDB(Base):
    __tablename__ = "retention_checks"
    __table_args__ = (UniqueConstraint("source_id", "day", name="uq_check_day"),)
    id = Column(String(36), primary_key=True, default=generate_uuid)
    source_id = Column(String(36), ForeignKey("diagnostic_reports.id", ondelete="CASCADE"), nullable=False)
    day = Column(Integer, nullable=False)
    due_at = Column(DateTime, nullable=False)
    session_id = Column(String(36), unique=True)
    result_id = Column(String(36))
    comparison = Column(JSON, nullable=True)
