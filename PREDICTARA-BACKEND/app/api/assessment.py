import logging
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, load_only

from app.api.deps import STAFF_ROLES, get_current_user, request_language
from app.core.config import settings
from app.core.database import get_db, iso, utcnow
from app.core.rate_limit import SlidingWindowLimiter
from app.data.seed_data import CONCEPTS_DB, QUESTIONS_DB, REASSESSMENT_QUESTIONS_DB
from app.models.db_models import (
    AssessmentAttemptDB,
    AssessmentSessionDB,
    AttemptEvidenceDB,
    ChapterDB,
    CurriculumRecordDB,
    DiagnosticReportDB,
    SchoolDB,
    UserDB,
)
from app.models.schemas import AssessmentSubmission, OCRRequest, PipelineResponse, Question, QuestionTelemetry
from app.services.bank_tests import Difficulty, bank_options, bank_target, make_bank_test
from app.services.bloom import reasoning_answers
from app.services.calibration import apply_teacher_reviews
from app.services.diagnostic_generator import generate_diagnostic_questions
from app.services.gemini_service import gemini_service
from app.services.graph import canonical_id, chapter_order, concept_metadata, curriculum_for, offered_chapters
from app.services.pipeline_engine import GradedResponse, PipelineInput, pipeline_engine
from app.services.question_bank import canonical, grade, to_public
from app.services.retention import finish_check
from app.services.sessions import abandon_open_sessions, claim_for_submission, is_live, release_claim

logger = logging.getLogger("predictara.assessment")

router = APIRouter(tags=["assessment"])

# Each rough-work upload spends a Gemini call from the shared daily quota, so cap it per user.
image_ai_limiter = SlidingWindowLimiter(settings.IMAGE_AI_MAX_CALLS, settings.IMAGE_AI_WINDOW_SECONDS)


def _serialize_questions(questions: List[Question], user: UserDB, include_answers: bool) -> List[dict]:
    if include_answers and user.role in STAFF_ROLES:
        return [q.model_dump(mode="json") for q in questions]
    return [to_public(q, diagnostic=True) for q in questions]


@router.get("/questions")
def get_assessment_questions(
    include_answers: bool = Query(False, description="Staff only: include the answer key"),
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Class 6 Mathematics seed assessment questions. Opens a session so the answers can be submitted."""
    questions = [canonical(q) for q in QUESTIONS_DB.values()]
    _issue_fixed_set(db, user, "diagnostic", questions)
    return _serialize_questions(questions, user, include_answers)


def _issue_fixed_set(db: Session, user: UserDB, kind: str, questions: List[Question]) -> None:
    """Records a fixed question set as an open session (reusing one issued in the last few minutes)."""
    ids = [q.id for q in questions]
    recent = (
        db.query(AssessmentSessionDB)
        .filter_by(user_id=user.id, kind=kind, status="open", chapter_id=None, concept_id=None)
        .order_by(AssessmentSessionDB.created_at.desc())
        .first()
    )
    if recent and is_live(recent) and [q.get("id") for q in (recent.questions or [])] == ids:
        return
    db.add(AssessmentSessionDB(
        user_id=user.id, kind=kind, mode="chapter", grade_level=6, subject="Mathematics",
        questions=[q.model_dump(mode="json") for q in questions],
    ))
    db.commit()


@router.get("/concepts")
def get_concepts(_: UserDB = Depends(get_current_user)):
    """The Class 6 Mathematics seed concept DAG."""
    return {cid: c.model_dump() for cid, c in CONCEPTS_DB.items()}


@router.get("/reassessment/questions")
def get_reassessment_questions(
    include_answers: bool = Query(False),
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Post-intervention reassessment questions (graded on the server when submitted)."""
    questions = [canonical(q) for q in REASSESSMENT_QUESTIONS_DB.values()]
    _issue_fixed_set(db, user, "reassessment", questions)
    return _serialize_questions(questions, user, include_answers)


@router.get("/onboarding/options")
def get_onboarding_options(
    grade: int = Query(6, ge=1, le=12),
    subject: str = Query("Mathematics"),
    _: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Chapters and student-friendly topics for the selected grade, subject and curriculum. Only names are sent:
    the concept graph itself (relationships, misconceptions, rules) stays on the server.
    """
    chapters = (
        db.query(ChapterDB)
        .filter(ChapterDB.class_level == grade, offered_chapters(), ChapterDB.subject.ilike(f"%{subject}%"))
        .order_by(*chapter_order())
        .all()
    )
    chapter_ids = [ch.id for ch in chapters]
    by_prefix = {ch.prefix: ch.id for ch in chapters}
    order = {cid: i for i, cid in enumerate(chapter_ids)}
    topics = []
    if chapters:
        records = (
            db.query(CurriculumRecordDB)
            .filter(
                CurriculumRecordDB.record_type == "concept",
                CurriculumRecordDB.chapter_id.in_(chapter_ids) | CurriculumRecordDB.prefix.in_(list(by_prefix)),
            )
            .all()
        )
        for r in records:
            chapter_id = r.chapter_id if r.chapter_id in order else by_prefix.get(r.prefix)
            if chapter_id:
                topics.append({"id": r.id, "name": r.name, "chapter_id": chapter_id})
        topics.sort(key=lambda t: (order[t["chapter_id"]], t["id"]))
    return {
        "grade": grade,
        "subject": subject,
        "curriculum": curriculum_for(grade, subject),
        "chapters": [
            {"id": ch.id, "number": ch.number, "name": ch.name, "domain": ch.domain,
             "class_level": ch.class_level, "subject": ch.subject}
            for ch in chapters
        ],
        "topics": topics,
        "question_range": {"min": settings.MIN_REAL_QUESTIONS_PER_TEST, "max": 20},
    }


def previous_report_for(db: Session, user_id: str, chapter_id: Optional[str], concept_id: Optional[str], grade, subject):
    """The student's latest report on the same chapter or topic (what a retake is compared with)."""
    q = (
        db.query(DiagnosticReportDB)
        .join(AssessmentAttemptDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
        .filter(AssessmentAttemptDB.user_id == user_id, DiagnosticReportDB.student_id == user_id,
                DiagnosticReportDB.grade_level == grade, DiagnosticReportDB.subject == subject)
    )
    if concept_id:
        q = q.filter(AssessmentAttemptDB.selected_concept_id == concept_id)
    elif chapter_id:
        q = q.filter(AssessmentAttemptDB.selected_chapter_id == chapter_id,
                     AssessmentAttemptDB.selected_concept_id.is_(None))
    else:
        q = q.filter(AssessmentAttemptDB.diagnostic_mode == "chapter", AssessmentAttemptDB.selected_chapter_id.is_(None),
                     AssessmentAttemptDB.selected_concept_id.is_(None))
    return q.order_by(DiagnosticReportDB.created_at.desc()).first()


def retake_concept_ids(db: Session, user_id: str, reassessment: bool, target: dict) -> Optional[List[str]]:
    """A retake tests the same concepts as the diagnostic it follows, so the two can be compared."""
    if not reassessment:
        return None
    prev = previous_report_for(db, user_id, target["chapter_id"], target["concept_id"], target["grade"], target["subject"])
    if not prev:
        return None
    return [canonical_id(d["concept_id"]) for d in (prev.diagnoses_matrix or []) if isinstance(d, dict) and d.get("concept_id")]


@router.get("/diagnostic/bank-options")
def diagnostic_bank_options(
    mode: str = "chapter", chapter_id: Optional[str] = None, concept_id: Optional[str] = None,
    grade: int = Query(6, ge=1, le=12), subject: str = "Mathematics", chapter_ids: Optional[str] = Query(None, max_length=2100),
    user: UserDB = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Counts only. Starting the test rechecks eligibility in case a teacher has edited the bank."""
    return bank_options(db, bank_target(db, mode, grade, subject, chapter_id, concept_id, chapter_ids))


@router.get("/diagnostic/generate")
def generate_diagnostic_assessment(
    mode: str = Query("chapter"),
    chapter_ids: Optional[str] = Query(None, max_length=2100),
    grade: int = Query(6, ge=1, le=12),
    subject: str = Query("Mathematics"),
    chapter_id: Optional[str] = Query(None),
    concept_id: Optional[str] = Query(None),
    include_answers: bool = Query(False, description="Staff only: include the answer key"),
    reassessment: bool = Query(False, description="Retake after practice: compared with the previous report"),
    comprehensive: bool = Query(False),
    difficulty: Optional[Difficulty] = Query(None, description="Bank only. Omit for the legacy diagnostic."),
    learning_difficulty_note: Optional[str] = Query(None, max_length=2000, description="What the student finds hard, in their own words"),
    language: str = Depends(request_language),
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Start a bank test or legacy diagnostic and store its questions in a private assessment session.
    Submit answers to /pipeline/evaluate with the returned session_id.
    """
    target = bank_target(db, mode, grade, subject, chapter_id, concept_id, chapter_ids)
    mode, grade, subject = target["mode"], target["grade"], target["subject"]
    chapter_id, concept_id = target["chapter_id"], target["concept_id"]
    preferred = retake_concept_ids(db, user.id, reassessment, target)
    if target.get("chapter_ids"):
        if reassessment:
            raise HTTPException(422, "Use a chapter or topic for a reassessment.")
        difficulty = difficulty or "mixed"
    if difficulty is not None or comprehensive:
        result = make_bank_test(db, target, user.id, difficulty or "mixed", preferred,
                                reassessment=reassessment, comprehensive=comprehensive)
    else:
        result = generate_diagnostic_questions(
            db=db, **target, user_id=user.id, prefer_concept_ids=preferred, language=language, reassessment=reassessment,
        )
    questions: List[Question] = result["questions"]
    abandon_open_sessions(db, user.id)
    session = AssessmentSessionDB(
        user_id=user.id,
        kind="reassessment" if reassessment else "diagnostic",
        mode=mode,
        grade_level=grade,
        subject=subject,
        chapter_id=chapter_id,
        concept_id=concept_id,
        questions=[q.model_dump(mode="json") for q in questions],
        state=({"note": (learning_difficulty_note or "").strip(),
                **{k: result[k] for k in ("written_task", "bloom_targets", "reasoning_tasks") if k in result}}
               if learning_difficulty_note or comprehensive else None),
    )
    db.add(session)
    db.commit()
    result["session_id"] = session.id
    result["questions"] = _serialize_questions(questions, user, include_answers)
    return result


@router.get("/diagnostic/classic/{session_id}")
def get_classic_status(session_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Recover one classic submission without sending answers again or returning the question bank."""
    session = (
        db.query(AssessmentSessionDB)
        .options(load_only(AssessmentSessionDB.status, AssessmentSessionDB.created_at))
        .filter(
            AssessmentSessionDB.id == session_id,
            AssessmentSessionDB.user_id == user.id,
            AssessmentSessionDB.kind != "adaptive",
        )
        .first()
    )
    if not session:
        raise HTTPException(status_code=404, detail="Assessment session not found")

    status = session.status
    if status == "open" and not is_live(session):
        status = "expired"
    report_id = None
    if status == "submitted":
        report_id = (
            db.query(DiagnosticReportDB.id)
            .join(AssessmentAttemptDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
            .filter(
                AssessmentAttemptDB.session_id == session_id,
                AssessmentAttemptDB.user_id == user.id,
                DiagnosticReportDB.student_id == user.id,
            )
            .scalar()
        )
    return {"session_id": session_id, "status": status, "report_id": report_id}


@router.post("/ocr/rough-work")
@router.post("/ocr/mathpix", include_in_schema=False)  # legacy path
def process_rough_work_ocr(payload: OCRRequest, user: UserDB = Depends(get_current_user)):
    """Reads handwritten rough work with Gemini vision. Several images are read in a single call."""
    images = list(payload.images)
    if payload.image_base64:
        images.insert(0, {"question_id": "image_1", "data": payload.image_base64})
    if not images:
        raise HTTPException(status_code=422, detail="Provide image_base64 or images")
    if any(len(i.get("data", "")) > settings.MAX_IMAGE_BASE64_CHARS for i in images):
        raise HTTPException(status_code=413, detail="Image too large")
    if not gemini_service.api_key:
        return {"status": "not_configured", "results": [], "text": "", "error": "AI image reading is not configured."}
    if not image_ai_limiter.check_and_hit(user.id):
        raise HTTPException(
            status_code=429, detail="You've uploaded a lot of photos. Please try again later.",
            headers={"Retry-After": str(image_ai_limiter.retry_after(user.id))},
        )
    results = gemini_service.read_rough_work(images)
    return {
        "status": "success" if results else "unavailable",
        "results": results,
        "text": results[0].get("transcription", "") if results else "",
    }


# -------------------------------------------------------------
# Evaluation
# -------------------------------------------------------------
def _load_session(db: Session, user: UserDB, submission: AssessmentSubmission) -> AssessmentSessionDB:
    """Every submission is graded against a question set the server issued to this user."""
    if submission.session_id:
        session = db.query(AssessmentSessionDB).filter_by(id=submission.session_id).first()
        if not session or session.user_id != user.id:
            raise HTTPException(status_code=404, detail="Assessment session not found")
        if session.status in ("submitted", "submitting"):
            raise HTTPException(status_code=409, detail="This assessment session has already been submitted")
        if not is_live(session):
            raise HTTPException(status_code=409, detail="This test has expired or was replaced by a newer one. Start a new diagnostic.")
        return session

    # Older clients don't send session_id: find the newest open session containing these questions.
    qids = {e.question_id for e in submission.evidence_list}
    for session in (
        db.query(AssessmentSessionDB)
        .filter(
            AssessmentSessionDB.user_id == user.id,
            AssessmentSessionDB.status == "open",
            AssessmentSessionDB.kind != "adaptive",
        )
        .order_by(AssessmentSessionDB.created_at.desc())
        .limit(10)
    ):
        if is_live(session) and qids & {q.get("id") for q in (session.questions or [])}:
            return session
    raise HTTPException(status_code=409, detail="No test in progress. Start a skill check first.")


def _school_moderation(db: Session, user: UserDB):
    school = None
    if user.school_id:
        school = db.query(SchoolDB).filter_by(id=user.school_id).first()
    if school is None:
        return settings.DEFAULT_MODERATOR_ENABLED, settings.MODERATOR_SLA_DAYS
    return bool(school.moderator_enabled_default), school.moderator_sla_days or settings.MODERATOR_SLA_DAYS


def _previous_scores(db, user_id, chapter_id, concept_id, grade, subject):
    """A topic recheck can follow a chapter test. Compare only that topic's own evidence."""
    if concept_id:
        reports = (db.query(DiagnosticReportDB.diagnoses_matrix)
                   .filter_by(student_id=user_id, grade_level=grade, subject=subject)
                   .order_by(DiagnosticReportDB.created_at.desc()).yield_per(20))
        for (matrix,) in reports:
            for d in matrix or []:
                if isinstance(d, dict) and canonical_id(d.get("concept_id")) == concept_id:
                    return {concept_id: float(d.get("accuracy", d.get("score", 0)))}
        return {}
    previous = previous_report_for(db, user_id, chapter_id, concept_id, grade, subject)
    if not previous:
        return {}
    return {
        canonical_id(d["concept_id"]): float(d.get("accuracy", d.get("score", 0)))
        for d in (previous.diagnoses_matrix or [])
        if isinstance(d, dict) and "concept_id" in d
    }


def _known_statuses(db: Session, user_id: str, grade: int, subject: str) -> Dict[str, str]:
    """The student's latest result per concept from earlier reports (used to explain gaps by weak prerequisites)."""
    out: Dict[str, str] = {}
    rows = (
        db.query(DiagnosticReportDB.diagnoses_matrix)
        .filter(DiagnosticReportDB.student_id == user_id, DiagnosticReportDB.subject == subject,
                DiagnosticReportDB.grade_level == grade)
        .order_by(DiagnosticReportDB.created_at.desc())
        .limit(30)
    )
    for (matrix,) in rows:
        for d in matrix or []:
            if isinstance(d, dict) and d.get("concept_id"):
                out.setdefault(canonical_id(d["concept_id"]), d.get("status") or "")
    return out


def filter_reports_for_role(role: str, reports: dict, moderator_status: Optional[str] = None) -> dict:
    """
    Students see only their own report; parents also see the parent brief; staff see everything.
    While a report is awaiting teacher review, students and parents see none of the narrative text.
    """
    if role in STAFF_ROLES:
        return reports
    if moderator_status == "PENDING_REVIEW":
        return {k: None for k in reports}
    hidden = {"teacher_report", "admin_summary"}
    if role == "STUDENT":
        hidden.add("parent_report")
    return {k: (None if k in hidden else v) for k, v in reports.items()}


def run_evaluation(
    db: Session,
    user: UserDB,
    evidence_list: List[QuestionTelemetry],
    session: AssessmentSessionDB,
    submission: AssessmentSubmission,
) -> PipelineResponse:
    """
    Grades answers on the server, runs the pipeline and saves attempt, evidence and report in one transaction.
    Only questions that belong to the session are accepted, and the session can be submitted exactly once.
    """
    session_questions: Dict[str, Question] = {q["id"]: Question(**q) for q in (session.questions or [])}

    graded: List[GradedResponse] = []
    for e in evidence_list:
        question = session_questions.get(e.question_id)
        if question is None:
            raise HTTPException(status_code=422, detail=f"Question '{e.question_id}' is not part of this test")
        is_correct, option = grade(question, e.selected_option_id)
        # First attempt: what the student picked before any change of mind (an unknown id is ignored).
        first = next((o for o in question.options if o.id == e.first_selected_option_id), None) or option
        if e.answer_changes == 0:
            first = option
        graded.append(
            GradedResponse(
                question=question,
                option=option,
                is_correct=is_correct,
                time_spent_seconds=e.time_spent_seconds,
                answer_changes=e.answer_changes,
                first_option=first,
                hint_used=e.hint_used,
            )
        )
    written_steps = reasoning_answers(session, submission)
    if (session.state or {}).get("retention_id") and (
            len(graded) != len(session_questions) or len({g.question.id for g in graded}) != len(graded)):
        raise HTTPException(422, "Answer every question in this delayed check.")
    if session.kind != "adaptive":
        needed = max(1, -(-len(session_questions) * settings.MIN_ANSWERED_FRACTION // 1))
        if (session.state or {}).get("written_task"):
            needed = len(session_questions)
            if len({g.question.id for g in graded}) != needed or len(graded) != needed:
                raise HTTPException(422, "Answer each multiple-choice question once before submitting.")
            if submission.written_answer and len(submission.written_answer.strip()) < 3:
                raise HTTPException(422, "Enter at least three characters or leave the written task for later.")
        elif submission.written_answer:
            raise HTTPException(422, "This test has no written task.")
        if len(graded) < needed:
            raise HTTPException(
                status_code=422,
                detail=f"Answer at least {int(needed)} of the {len(session_questions)} questions before submitting.",
            )
    images = [
        {"question_id": g.question.id, "data": e.rough_work_image_base64}
        for e, g in zip(evidence_list, graded, strict=True)
        if e.rough_work_image_base64
    ]
    if images and gemini_service.api_key and not image_ai_limiter.check_and_hit(user.id):
        images = []  # over the per-user photo budget: grade normally, skip the AI reading

    claim_for_submission(db, session)
    try:
        return _evaluate_claimed(db, user, evidence_list, graded, images, session, submission, written_steps)
    except BaseException:
        release_claim(db, session.id)
        raise


def _evaluate_claimed(db, user, evidence_list, graded, images, session, submission, written_steps) -> PipelineResponse:

    grade_level = session.grade_level or user.grade_level or 6
    subject = session.subject or "Mathematics"
    moderator_enabled, sla_days = _school_moderation(db, user)
    if user.role in STAFF_ROLES:
        # A teacher trying a diagnostic is not a student: nothing to review unless they ask for it.
        moderator_enabled = bool(submission.moderator_override)
    is_reassessment = session.kind == "reassessment" or bool((session.state or {}).get("reassessment"))

    meta = concept_metadata(db, {g.question.concept_id for g in graded})
    apply_teacher_reviews(db, meta, user, grade_level, subject)
    result = pipeline_engine.process(
        PipelineInput(
            student_id=user.id,
            student_name=user.full_name,
            grade_level=grade_level,
            subject=subject,
            assessment_id=("retention_" + session.state["retention_id"] if session.kind == "retention" else submission.assessment_id),
            responses=graded,
            concept_meta=meta,
            moderator_enabled=moderator_enabled,
            moderator_sla_days=sla_days,
            previous_scores=_previous_scores(db, user.id, session.chapter_id, session.concept_id, grade_level, subject) if is_reassessment else {},
            known_statuses=_known_statuses(db, user.id, grade_level, subject),
            session_id=session.id if session else None,
            images=images,
            student_note=(submission.learning_difficulty_note or (session.state or {}).get("note") or None) if session else submission.learning_difficulty_note,
        )
    )

    try:
        now = utcnow()
        attempt = AssessmentAttemptDB(
            user_id=user.id,
            session_id=session.id if session else None,
            assessment_id=("retention_" + session.state["retention_id"] if session.kind == "retention" else submission.assessment_id),
            diagnostic_mode=(session.mode if session else None) or submission.diagnostic_mode or "chapter",
            chapter_ids=sorted({q["chapter_id"] for q in session.questions}) if session.mode in ("subject", "chapters") else None,
            selected_chapter_id=session.chapter_id,
            selected_concept_id=session.concept_id,
            learning_difficulty_note=(submission.learning_difficulty_note or (session.state or {}).get("note") or None),
            is_reassessment=is_reassessment,
            status="COMPLETED",
            started_at=session.created_at if session else now,
            completed_at=now,
            total_time_spent_seconds=sum(g.time_spent_seconds for g in graded),
        )
        db.add(attempt)
        db.flush()

        for e, g in zip(evidence_list, graded, strict=True):
            db.add(
                AttemptEvidenceDB(
                    attempt_id=attempt.id,
                    question_id=g.question.id,
                    concept_id=g.question.concept_id,
                    selected_option_id=g.option.id,
                    is_correct=g.is_correct,
                    time_spent_seconds=g.time_spent_seconds,
                    answer_changes=g.answer_changes,
                    rough_work_image_base64=e.rough_work_image_base64,
                    ocr_raw_transcription=(g.ocr or {}).get("text") or None,
                )
            )

        task = (session.state or {}).get("written_task")
        if task:
            result.evidence_summary["bloom_targets"] = session.state["bloom_targets"]
            task = {**task, "assigned_at": iso(now)}
            if submission.written_answer:
                task.update(answer=submission.written_answer.strip(), submitted_at=iso(now))
        report = DiagnosticReportDB(
            creative_task=task,
            reasoning=written_steps,
            attempt_id=attempt.id,
            student_id=user.id,
            student_name=user.full_name,
            grade_level=grade_level,
            subject=subject,
            evidence_summary=result.evidence_summary,
            diagnoses_matrix=[d.model_dump(mode="json") for d in result.diagnoses],
            weak_concepts=result.weak_concepts,
            prerequisite_gaps=result.prerequisite_gaps,
            risk_prediction=result.risk_prediction.model_dump(mode="json"),
            prescription=[p.model_dump(mode="json") for p in result.prescription],
            recovery_path=result.recovery_path,
            learning_delivery=[m.model_dump(mode="json") for m in result.learning_delivery],
            learning_impact=[i.model_dump(mode="json") for i in result.learning_impact],
            student_report=result.reports.student_report,
            parent_report=result.reports.parent_report,
            teacher_report=result.reports.teacher_report,
            admin_summary=result.reports.admin_summary,
            moderator_status=result.moderator_status,
            dispatched_at=now if result.moderator_status == "AUTO_DISPATCHED" else None,
        )
        db.add(report)
        db.flush()
        finish_check(db, report, session, graded, user, now)

        if session.kind == "adaptive":
            # Persist the served snapshot, not hundreds of unseen alternatives. Include a final
            # unanswered item shown before an early finish so that a retake cannot reuse it.
            shown = {g.question.id for g in graded} | {(session.state or {}).get("current")}
            session.questions = [q for q in session.questions if q["id"] in shown]
        session.status = "submitted"
        session.submitted_at = now
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to save assessment for user %s", user.id)
        raise HTTPException(status_code=500, detail="Failed to save assessment results") from None

    result.attempt_id = attempt.id
    result.report_id = report.id
    visible = filter_reports_for_role(
        user.role, result.reports.model_dump(include={"student_report", "parent_report", "teacher_report", "admin_summary"}),
        result.moderator_status,
    )
    text_keys = ("student_report", "parent_report", "teacher_report", "admin_summary")
    result.reports = result.reports.model_copy(update={k: (visible.get(k) or "") for k in text_keys})
    if user.role not in STAFF_ROLES:
        # Practice questions are answered later on the practice page: never ship their answer key.
        result.learning_delivery = [
            m.model_copy(update={"practice_questions": [_without_answers(q) for q in m.practice_questions]})
            for m in result.learning_delivery
        ]
    return result


def _without_answers(q: Question) -> Question:
    return q.model_copy(update={
        "correct_option_id": None,
        "solution_steps": [],
        "options": [
            o.model_copy(update={"is_correct": False, "rationale": None, "error_category": None, "error_code": None})
            for o in q.options
        ],
    })


@router.post("/pipeline/evaluate", response_model=PipelineResponse)
def evaluate_assessment(
    submission: AssessmentSubmission,
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Grades the submission on the server, runs the 10-stage pipeline and saves everything in one transaction."""
    seen = set()
    for e in submission.evidence_list:
        if e.question_id in seen:
            raise HTTPException(status_code=422, detail=f"Duplicate answer for question '{e.question_id}'")
        seen.add(e.question_id)
        if e.rough_work_image_base64 and len(e.rough_work_image_base64) > settings.MAX_IMAGE_BASE64_CHARS:
            raise HTTPException(status_code=413, detail=f"Rough-work image for '{e.question_id}' is too large")
    session = _load_session(db, user, submission)
    if session.kind == "adaptive":
        raise HTTPException(status_code=409, detail="Adaptive sessions are finished via /diagnostic/adaptive/{id}/finish")
    return run_evaluation(db, user, submission.evidence_list, session, submission)
