from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.config import settings

RoleLiteral = Literal["STUDENT", "TEACHER", "PARENT", "ADMIN"]


def offered_classes_text() -> str:
    """"Class 6 or Class 7" for the classes in OFFERED_CLASSES."""
    names = [f"Class {c}" for c in settings.offered_classes]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def offered_class(value: Optional[int]) -> Optional[int]:
    """Only a class the app offers (OFFERED_CLASSES) can be picked."""
    if value is not None and value not in settings.offered_classes:
        raise ValueError(f"Choose {offered_classes_text()}.")
    return value


def _strong_password(value: str) -> str:
    """Rejects the passwords that get guessed first: few distinct characters, digits only, or well-known ones."""
    if len(set(value)) < 5 or value.isdigit() or value.lower() in _COMMON_PASSWORDS:
        raise ValueError("Password is too easy to guess. Use a longer phrase or mix letters and numbers.")
    return value


_COMMON_PASSWORDS = {
    "password", "password1", "password123", "passw0rd", "qwertyuiop", "qwerty123", "iloveyou", "letmein123",
    "welcome123", "admin123", "abc12345", "abcd1234", "1q2w3e4r", "predictara",
}


def _clean_name(value: str) -> str:
    value = " ".join(value.split())
    if not value:
        raise ValueError("Name cannot be blank")
    return value


class ErrorCategory(str, Enum):
    CALCULATION_ARITHMETIC = "CALCULATION_ARITHMETIC"
    FORMULA_CONFUSION = "FORMULA_CONFUSION"
    PREREQUISITE_CONCEPT_GAP = "PREREQUISITE_CONCEPT_GAP"
    MISCONCEPTION_REPRESENTATION = "MISCONCEPTION_REPRESENTATION"
    IMPULSIVE_GUESS = "IMPULSIVE_GUESS"


# -------------------------------------------------------------
# Questions
# -------------------------------------------------------------
class QuestionOption(BaseModel):
    id: str
    key: str  # 'A', 'B', 'C', 'D'
    text: str
    is_correct: bool = False
    error_category: Optional[ErrorCategory] = None
    error_code: Optional[str] = None
    rationale: Optional[str] = None


BloomLevel = Literal["remember", "understand", "apply", "analyse", "evaluate", "create"]
# A provisional tag for legacy content. Difficulty is deliberately absent.
BLOOM_BY_SKILL = {
    "factual_recall": "remember", "judgement": "evaluate",
    "prerequisite_understanding": "remember", "basic_understanding": "understand",
    "concept_application": "apply", "conceptual_reasoning": "analyse", "higher_order_thinking": "evaluate",
}


class Question(BaseModel):
    """Full question including the answer key. Never send this to a student."""

    id: str
    concept_id: str
    concept_name: str
    chapter_id: Optional[str] = None
    title: str
    prompt: str
    text: Optional[str] = None
    options: List[QuestionOption]
    correct_option_id: Optional[str] = None
    difficulty: str = "medium"
    category: str = "concept_application"
    bloom_level: Optional[BloomLevel] = None
    bloom_source: str = "suggested"
    learning_objective: Optional[str] = None
    benchmark_seconds: int = 120
    solution_steps: List[str] = []

    @model_validator(mode="after")
    def populate_compatibility_fields(self):
        if not self.bloom_level:
            # The legacy sample category includes routine multi-step calculations.
            # Reserve Evaluate for explicit judgement items or individual classifications.
            if self.id.startswith("q_smp_") and self.category == "higher_order_thinking":
                self.bloom_level = "apply"
            else:
                self.bloom_level = BLOOM_BY_SKILL.get(self.category, "apply")
        if not self.learning_objective:
            self.learning_objective = f"{self.bloom_level.capitalize()} {self.concept_name}"
        if not self.text and self.prompt:
            self.text = self.prompt
        if not self.correct_option_id and self.options:
            for opt in self.options:
                if opt.is_correct:
                    self.correct_option_id = opt.id
                    break
        return self


class PublicQuestionOption(BaseModel):
    id: str
    key: str
    text: str


class PublicQuestion(BaseModel):
    """Student-facing question: no answer key, rationales or error taxonomy."""

    id: str
    concept_id: str
    concept_name: str
    chapter_id: Optional[str] = None
    title: str
    prompt: str
    text: Optional[str] = None
    options: List[PublicQuestionOption]
    difficulty: str = "medium"
    category: str = "concept_application"
    benchmark_seconds: int = 120


class Concept(BaseModel):
    id: str
    code: str
    name: str
    grade_level: int = 6
    subject: str = "Mathematics"
    domain: str = "Number Systems"
    description: str
    prerequisites: List[str] = []
    downstream_impact: List[str] = []
    mastery_threshold: float = 0.75


# -------------------------------------------------------------
# Stage 1: Learning evidence
# -------------------------------------------------------------
class QuestionTelemetry(BaseModel):
    question_id: str = Field(max_length=150)
    selected_option_id: str = Field(max_length=150)
    time_spent_seconds: int = Field(ge=0, le=3600)
    answer_changes: int = Field(default=0, ge=0, le=100)
    # The option the student picked first, before any change of mind (defaults to the final answer).
    first_selected_option_id: Optional[str] = Field(default=None, max_length=150)
    # The student opened a hint (the tutor) on this question before answering.
    hint_used: bool = False
    option_switch_sequence: List[Dict[str, Any]] = []
    rough_work_image_base64: Optional[str] = None
    # Legacy fields from older clients. Ignored: the server derives both from the question bank.
    concept_id: Optional[str] = Field(default=None, max_length=100)
    is_correct: Optional[bool] = None


class ReasoningResponse(BaseModel):
    model_config = {"str_strip_whitespace": True, "extra": "forbid"}
    question_id: str = Field(min_length=1, max_length=100)
    steps: List[str] = Field(min_length=1, max_length=3)

    @field_validator("steps")
    @classmethod
    def check_steps(cls, steps):
        if any(len(s) > 1000 for s in steps) or not any(steps):
            raise ValueError("Give at least one step. Each step can contain up to 1,000 characters.")
        return steps


class AssessmentSubmission(BaseModel):
    reasoning: List[ReasoningResponse] = Field(default_factory=list, max_length=4)
    written_answer: Optional[str] = Field(None, max_length=3000)
    # Session returned by /diagnostic/generate or /reassessment/questions. Recommended.
    session_id: Optional[str] = Field(default=None, max_length=64)
    # Legacy: ignored. The student is always the authenticated user.
    student_id: Optional[str] = Field(default=None, max_length=64)
    student_name: Optional[str] = Field(default=None, max_length=255)
    grade_level: Optional[int] = Field(default=None, ge=1, le=12)
    subject: Optional[str] = Field(default=None, max_length=100)
    assessment_id: str = Field(default="diag_class6_math_01", max_length=100)
    diagnostic_mode: Optional[str] = Field(default="chapter", max_length=50)
    chapter_id: Optional[str] = Field(default=None, max_length=100)
    concept_id: Optional[str] = Field(default=None, max_length=100)
    learning_difficulty_note: Optional[str] = Field(default=None, max_length=2000)
    is_reassessment: Optional[bool] = False
    evidence_list: List[QuestionTelemetry] = Field(min_length=1, max_length=100)
    # Only honoured for TEACHER/ADMIN callers.
    moderator_override: Optional[bool] = None


class GradedItem(BaseModel):
    bloom_level: Optional[BloomLevel] = None
    attempts: int = 1
    question_id: str
    concept_id: str
    selected_option_id: str
    correct_option_id: Optional[str]
    is_correct: bool
    rationale: Optional[str] = None
    # Shown in the answer review after submission.
    prompt: Optional[str] = None
    concept_name: Optional[str] = None
    selected_text: Optional[str] = None
    correct_text: Optional[str] = None
    # First attempt, when the student changed their answer before submitting.
    first_selected_option_id: Optional[str] = None
    first_selected_text: Optional[str] = None
    first_attempt_correct: Optional[bool] = None
    time_spent_seconds: Optional[int] = None
    answer_changes: Optional[int] = None
    unsure: bool = False
    hint_used: bool = False


# -------------------------------------------------------------
# Stages 2-9
# -------------------------------------------------------------
class ConceptMasteryScore(BaseModel):
    concept_id: str
    concept_name: str
    score: float
    status: str  # 'mastered' | 'developing' | 'weak' | 'insufficient_evidence'
    mastery_label: Optional[str] = None
    gap_status: str = "none"
    transfer_evidence: bool = False
    threshold_source: str = "curriculum_default"
    learning_objective: Optional[str] = None
    bloom_levels: List[str] = []
    evidence_status: str = "sufficient"
    independent_question_ids: List[str] = []
    independent_correct: int = 0
    mastery_threshold: float = 0.75
    confidence: float
    accuracy: float
    avg_time_seconds: int
    answer_changes: int
    detected_error_category: Optional[ErrorCategory] = None
    error_patterns: List[str] = []
    supporting_question_ids: List[str] = []
    downstream_impact: List[str] = []
    prerequisite_gap: bool = False
    priority_rank: int = 1
    reason: str
    # Share of this concept's questions answered correctly at the first attempt.
    first_attempt_accuracy: Optional[float] = None
    # Weak or unconfirmed prerequisites of this concept that probably explain the difficulty: [{concept_id, concept_name, status, source}]
    linked_prerequisites: List[Dict[str, Any]] = []
    # Candidate misconceptions from the CIG's library, offered only after repeated errors: [{id, name, evidence, follow_up}]
    candidate_misconceptions: List[Dict[str, Any]] = []
    # The CIG's mastery rule for this concept (what a teacher should see before calling it mastered).
    mastery_rule: Optional[str] = None
    # Still not mastered in a retake taken after practice: needs a teacher, not just more of the same practice.
    persistent_gap: bool = False


class RiskPrediction(BaseModel):
    needs_recheck: bool = False
    overall_risk_level: str  # 'LOW' | 'MODERATE' | 'HIGH' | 'CRITICAL'
    risk_score: float
    blocked_future_topics: List[str]
    longitudinal_trajectory_note: str


class PrescriptionItem(BaseModel):
    step_number: int
    concept_id: str
    concept_name: str
    priority: str
    is_prerequisite_gap: bool
    pedagogical_focus: str
    learning_objective: Optional[str] = None
    suggested_actions: List[str] = []
    recommended_duration_mins: int
    # Why this step is on the path when the concept itself was not a measured gap (e.g. an added prerequisite).
    reason: Optional[str] = None
    # Added because the student is still struggling after practice.
    is_additional: bool = False


class WorkedExample(BaseModel):
    problem: str
    step_by_step: List[str]
    solution: str


class LearningDeliveryModule(BaseModel):
    concept_id: str
    concept_name: str
    micro_explanation: str
    worked_examples: List[WorkedExample]
    practice_questions: List[Question]


class ImpactEvaluation(BaseModel):
    independent_improvement: bool = False
    concept_id: str
    concept_name: str
    mastery_before: float
    mastery_after: float
    delta: float
    status_progression: str
    # True when mastery_after is an estimate rather than a measured reassessment result.
    is_projected: bool = True


class ThreeTierReports(BaseModel):
    student_report: str
    parent_report: str
    teacher_report: str
    admin_summary: str
    source: str = "fallback"  # 'gemini' | 'fallback'
    # Gemini's reading of attached rough-work images: [{question_id, transcription, first_mistake}]
    rough_work: List[Dict[str, Any]] = []
    # Patterns across the answers (a misconception that shows up in several topics, a habit, a strength):
    # [{finding, kind, questions: [question numbers]}]
    key_findings: List[Dict[str, Any]] = []


class PipelineResponse(BaseModel):
    student_id: str
    student_name: str
    assessment_id: str
    attempt_id: Optional[str] = None
    report_id: Optional[str] = None
    session_id: Optional[str] = None
    graded_items: List[GradedItem] = []
    evidence_summary: Dict[str, Any]
    concept_graph: Dict[str, Any]
    diagnoses: List[ConceptMasteryScore]
    weak_concepts: List[str]  # concept ids
    weak_concept_names: List[str] = []
    prerequisite_gaps: List[str]  # concept ids
    prerequisite_gap_names: List[str] = []
    risk_prediction: RiskPrediction
    prescription: List[PrescriptionItem]
    recovery_path: List[Dict[str, Any]]
    learning_delivery: List[LearningDeliveryModule]
    learning_impact: List[ImpactEvaluation]
    reports: ThreeTierReports
    moderator_status: str
    moderator_sla_days: int


# -------------------------------------------------------------
# Users & authentication
# -------------------------------------------------------------
class LoginRequest(BaseModel):
    email: str = Field(max_length=255)
    password: str
    # The tab picked on the sign-in page (Student, Teacher, Parent or Admin). Optional; when given, the account must
    # have that role. It never grants a role: roles are assigned by an administrator.
    role: Optional[str] = Field(default=None, max_length=20)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)
    # Legacy: ignored. Self-registration always creates a STUDENT account.
    role: Optional[str] = None
    grade_level: Optional[int] = 6
    # Legacy: ignored. A school is joined only with its code (anyone could guess or copy a school id).
    school_id: Optional[str] = Field(default=None, max_length=64)
    school_code: Optional[str] = Field(default=None, max_length=64)
    section: Optional[str] = Field(default="A", max_length=255)
    # A child's family code: the account is then a PARENT account linked to that child (in the child's school).
    family_code: Optional[str] = Field(default=None, max_length=20)

    _pw = field_validator("password")(_strong_password)
    _name = field_validator("full_name")(_clean_name)
    _class = field_validator("grade_level")(offered_class)


class UserResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    grade_level: int
    section: Optional[str] = "A"
    school_id: Optional[str] = None
    target_goal: Optional[str] = None
    token: Optional[str] = None


class ProfileUpdateRequest(BaseModel):
    # Legacy: ignored unless the caller is an ADMIN editing another user.
    user_id: Optional[str] = Field(default=None, max_length=64)
    full_name: Optional[str] = Field(default=None, max_length=255)
    grade_level: Optional[int] = None
    subject: Optional[str] = Field(default=None, max_length=100)
    target_goal: Optional[str] = Field(default=None, max_length=255)
    role: Optional[str] = None  # ignored; use the role endpoint

    _class = field_validator("grade_level")(offered_class)


class RoleUpdateRequest(BaseModel):
    role: RoleLiteral

    @field_validator("role", mode="before")
    @classmethod
    def upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class AdminUserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: RoleLiteral = "STUDENT"
    grade_level: Optional[int] = 6
    section: Optional[str] = Field(default="A", max_length=255)

    _pw = field_validator("password")(_strong_password)
    _name = field_validator("full_name")(_clean_name)
    _class = field_validator("grade_level")(offered_class)

    @field_validator("role", mode="before")
    @classmethod
    def upper(cls, v):
        return v.upper() if isinstance(v, str) else v


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    _pw = field_validator("new_password")(_strong_password)


class PasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)

    _pw = field_validator("new_password")(_strong_password)


class ParentLinkRequest(BaseModel):
    parent_id: str
    student_id: str


# -------------------------------------------------------------
# Moderator
# -------------------------------------------------------------
class ModeratorApprovalRequest(BaseModel):
    teacher_remarks: Optional[str] = Field(default=None, max_length=5000)


class ModeratorSettingsRequest(BaseModel):
    moderator_enabled: bool
    sla_days: Optional[int] = Field(default=None, ge=1, le=30)


class ModeratorQueueItem(BaseModel):
    validation: Optional[Dict[str, int]] = None
    escalated: bool = False
    can_validate: bool = False
    id: str
    attempt_id: str
    student_id: Optional[str] = None
    student_name: str
    grade: str
    subject: str
    submitted_at: str
    sla_remaining: str
    status: str
    ai_summary: str
    detected_gap: str
    teacher_remarks: Optional[str] = ""
    dispatched_at: Optional[str] = None


# -------------------------------------------------------------
# Curriculum (CIG) editing
# -------------------------------------------------------------
RecordStatus = Literal["verified", "needs_revision", "draft"]


class RecordUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    evidence_or_trigger: Optional[str] = None
    intervention_or_followup: Optional[str] = None
    source_or_target: Optional[str] = None
    relation: Optional[str] = None
    status: Optional[RecordStatus] = None
    verified_by: Optional[str] = None
    verification_notes: Optional[str] = None


class ResourceCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=8, max_length=500)
    kind: Literal["video", "activity"] = "video"
    description: Optional[str] = Field(default=None, max_length=500)

    @field_validator("url")
    @classmethod
    def http_link(cls, v: str) -> str:
        v = v.strip()
        if not v.lower().startswith(("https://", "http://")) or any(c.isspace() for c in v):
            raise ValueError("Enter a full web link starting with https://")
        return v


class RecordVerifyRequest(BaseModel):
    status: RecordStatus = "verified"
    verified_by: Optional[str] = None  # defaults to the caller's name
    verification_notes: Optional[str] = ""


class CustomQuestionCreateRequest(BaseModel):
    concept_id: str = Field(max_length=100)
    chapter_id: Optional[str] = Field(default=None, max_length=50)
    title: str = Field(min_length=1, max_length=255)
    prompt: str = Field(min_length=1)
    options: List[QuestionOption] = Field(min_length=2, max_length=6)
    difficulty: Literal["easy", "medium", "hard", "advanced"] = "medium"
    category: str = Field(default="concept_application", max_length=50)
    solution_steps: List[str] = []
    bloom_level: Optional[BloomLevel] = None
    learning_objective: Optional[str] = Field(default=None, max_length=500)
    benchmark_seconds: Optional[int] = Field(default=None, ge=5, le=3600)
    scoring_cautions: Optional[str] = None
    author: Optional[str] = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def exactly_one_correct(self):
        if sum(1 for o in self.options if o.is_correct) != 1:
            raise ValueError("Exactly one option must have is_correct=true")
        if len({o.id for o in self.options}) != len(self.options):
            raise ValueError("Option ids must be unique")
        return self


class BloomSuggestionRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=1600)
    choices: List[str] = Field(min_length=2, max_length=6)

    @field_validator("choices")
    @classmethod
    def bound_choices(cls, values):
        if any(not x.strip() or len(x) > 500 for x in values):
            raise ValueError("Include two to six short choices.")
        return values


class QuestionStatusRequest(BaseModel):
    bloom_level: Optional[BloomLevel] = None
    learning_objective: Optional[str] = Field(None, max_length=500)
    status: RecordStatus
    notes: Optional[str] = Field(default=None, max_length=1000)


class ChapterUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    number: Optional[int] = Field(default=None, ge=1, le=99)
    domain: Optional[str] = Field(default=None, max_length=100)


class AIConceptsRequest(BaseModel):
    count: int = Field(default=5, ge=1, le=8)


class AIQuestionsRequest(BaseModel):
    test_count: int = Field(default=6, ge=1, le=8)
    practice_count: int = Field(default=4, ge=0, le=4)


class ConceptCreateRequest(BaseModel):
    id: Optional[str] = Field(default=None, max_length=100)
    chapter_id: str = Field(max_length=50)
    name: str = Field(min_length=1)
    description: str = ""
    domain: Optional[str] = Field(default=None, max_length=100)
    class_level: Optional[int] = None
    subject: Optional[str] = Field(default=None, max_length=100)
    prerequisites: Optional[List[str]] = []
    author: Optional[str] = Field(default=None, max_length=255)


class ChapterCreateRequest(BaseModel):
    id: Optional[str] = Field(default=None, max_length=50)
    number: int = Field(ge=1, le=99)
    name: str = Field(min_length=1)
    prefix: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9]+$")
    domain: str = Field(max_length=100)
    pages: Optional[int] = 20
    class_level: int = 6
    subject: str = Field(default="Mathematics", max_length=100)

    _class = field_validator("class_level")(offered_class)


class EdgeCreateRequest(BaseModel):
    source_id: str = Field(max_length=100)
    target_id: str = Field(max_length=100)
    relation: str = Field(default="prerequisite_for", max_length=50)
    description: Optional[str] = None
    author: Optional[str] = Field(default=None, max_length=255)


# -------------------------------------------------------------
# Learning modules, practice & teacher interventions
# -------------------------------------------------------------
class ModuleCompletionRequest(BaseModel):
    user_id: Optional[str] = Field(default=None, max_length=64)  # legacy: ignored; taken from the token
    module_id: str = Field(max_length=100)
    concept_id: str = Field(max_length=100)
    status: Literal["pending", "in_progress", "completed"] = "completed"
    progress_percent: int = Field(default=100, ge=0, le=100)


class PracticeHintRequest(BaseModel):
    question_id: str = Field(max_length=150)


class PracticeAttemptRequest(BaseModel):
    user_id: Optional[str] = Field(default=None, max_length=64)  # legacy: ignored; taken from the token
    module_id: str = Field(max_length=100)
    concept_id: str = Field(max_length=100)
    question_id: str = Field(max_length=150)
    difficulty: str = Field(default="medium", max_length=20)
    selected_option_id: str = Field(max_length=150)
    is_correct: Optional[bool] = None  # legacy: ignored; graded on the server
    time_spent_seconds: int = Field(default=30, ge=0, le=3600)
    # 1 = first try at this question, 2 = the retry after a hint. A wrong first try gets a hint, not the answer.
    try_number: int = Field(default=1, ge=1, le=2)
    # Help seen before this answer: none, hint (a hint or the first step) or solution (a worked solution of a
    # similar question just before).
    help: Literal["none", "hint", "solution"] = "none"


class TeacherInterventionRequest(BaseModel):
    teacher_id: Optional[str] = Field(default=None, max_length=64)  # legacy: ignored; taken from the token
    teacher_name: Optional[str] = Field(default=None, max_length=255)
    student_id: str = Field(max_length=64)
    student_name: Optional[str] = Field(default=None, max_length=255)
    concept_id: str = Field(max_length=100)
    report_id: Optional[str] = Field(default=None, max_length=64)
    recommended_module_id: Optional[str] = Field(default=None, max_length=100)
    observation: str = Field(min_length=1, max_length=5000)
    action_taken: Optional[str] = Field(default=None, max_length=2000)
    mastery_before: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    mastery_after: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class LiveReportRequest(BaseModel):
    student_name: str = "Sample Student"
    grade_level: int = Field(default=6, ge=1, le=12)
    subject: str = "Mathematics"
    weak_concepts: List[str] = []
    prerequisite_gaps: List[str] = []
    risk_level: str = "MODERATE"
    evidence_summary: Optional[Dict[str, Any]] = None


class OCRRequest(BaseModel):
    image_base64: Optional[str] = None  # single image (legacy shape)
    images: List[Dict[str, str]] = Field(default=[], max_length=10)  # [{question_id, data}]
