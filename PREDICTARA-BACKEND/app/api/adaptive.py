import copy
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, object_session

from app.api.assessment import _known_statuses, retake_concept_ids, run_evaluation
from app.api.deps import get_current_user, request_language
from app.core.config import settings
from app.core.database import get_db
from app.models.db_models import AssessmentAttemptDB, AssessmentSessionDB, DiagnosticReportDB, UserDB
from app.models.schemas import AssessmentSubmission, PipelineResponse, Question, QuestionTelemetry
from app.services import adaptive
from app.services.bank_tests import adaptive_pool
from app.services.diagnostic_generator import generate_diagnostic_questions
from app.services.graph import upstream_map
from app.services.question_bank import grade, to_public
from app.services.sessions import abandon_open_sessions, is_live, resolve_target

router = APIRouter(tags=["adaptive diagnostic"])

MIN_TO_FINISH = 3


class AdaptiveStartRequest(BaseModel):
    mode: str = "chapter"
    difficulty: Optional[Literal["mixed"]] = None  # adaptive tests need multiple levels
    grade: int = Field(default=6, ge=1, le=12)
    subject: str = "Mathematics"
    chapter_id: Optional[str] = None
    concept_id: Optional[str] = None
    # Retake after practice: the report is compared with the student's previous one.
    reassessment: bool = False
    # Optional: what the student finds hard, in their own words. Shown to the teacher with the report.
    learning_difficulty_note: Optional[str] = Field(default=None, max_length=2000)


class AdaptiveAnswerRequest(BaseModel):
    question_id: str
    selected_option_id: str
    time_spent_seconds: int = Field(ge=0, le=3600)
    answer_changes: int = Field(default=0, ge=0, le=100)
    first_selected_option_id: Optional[str] = Field(default=None, max_length=150)
    hint_used: bool = False


def _session(db: Session, user: UserDB, session_id: str) -> AssessmentSessionDB:
    s = db.query(AssessmentSessionDB).filter_by(id=session_id, user_id=user.id, kind="adaptive").first()
    if not s or s.user_id != user.id:
        raise HTTPException(status_code=404, detail="Adaptive session not found")
    return s


def _ensure_open(s: AssessmentSessionDB) -> None:
    if s.status in ("submitted", "submitting"):
        raise HTTPException(status_code=409, detail="This session has already been submitted")
    if not is_live(s):
        raise HTTPException(status_code=409, detail="This test has expired or was replaced by a newer one. Start a new diagnostic.")


def _question(s: AssessmentSessionDB, question_id: Optional[str]) -> Optional[dict]:
    return next((q for q in (s.questions or []) if q["id"] == question_id), None) if question_id else None


def _report_id(s: AssessmentSessionDB) -> Optional[str]:
    """Report produced by this session, so a client that lost the finish response can still open it."""
    if s.status != "submitted":
        return None
    db = object_session(s)
    row = (
        db.query(DiagnosticReportDB.id)
        .join(AssessmentAttemptDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
        .filter(AssessmentAttemptDB.session_id == s.id)
        .first()
    )
    return row[0] if row else None


def _view(s: AssessmentSessionDB) -> dict:
    state = s.state or {}
    current = _question(s, state.get("current"))
    question = to_public(Question(**current), diagnostic=True) if current and not state.get("done") else None
    if s.status != "open" or not is_live(s):
        question = None
    return {
        "session_id": s.id,
        "status": s.status if s.status != "open" or is_live(s) else "expired",
        "report_id": _report_id(s),
        "question": question,
        "progress": adaptive.progress(state),
    }


@router.post("/diagnostic/adaptive/start")
def start_adaptive(payload: AdaptiveStartRequest, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db),
                   language: str = Depends(request_language)):
    """Starts an adaptive diagnostic and returns the first question."""
    target = resolve_target(db, payload.mode, payload.grade, payload.subject, payload.chapter_id, payload.concept_id)
    preferred = retake_concept_ids(db, user.id, payload.reassessment, target)
    used = set()
    if payload.difficulty is not None:
        questions, primary, seen = adaptive_pool(db, target, user.id, preferred, payload.reassessment)
        used = {q.id for q in questions if q.id in seen["ids"]}
    else:
        generated = generate_diagnostic_questions(
            db=db, **target, user_id=user.id, prefer_concept_ids=preferred, language=language,
            reassessment=payload.reassessment,
        )
        questions = generated["questions"]
        primary = set(generated["resolved_concepts"])
    pool = [q.model_dump(mode="json") for q in questions]
    most = min(settings.ADAPTIVE_MAX_QUESTIONS, sum(q.concept_id in primary for q in questions))
    if most < MIN_TO_FINISH:
        raise HTTPException(409, "This topic needs more questions for a diagnostic.")
    state = adaptive.new_state(min(settings.ADAPTIVE_MIN_QUESTIONS, most), most)
    topics = {q.concept_id for q in questions}
    statuses = _known_statuses(db, user.id, target["grade"], target["subject"])
    state.update(primary=sorted(primary), upstream=upstream_map(db, topics), used=sorted(used),
                 history={cid: statuses[cid] for cid in topics if cid in statuses}, reassessment=payload.reassessment)
    if primary and all(statuses.get(cid) == "mastered" for cid in primary):
        state["target"] = 2
    first = adaptive.pick_next(pool, state)
    state["current"] = first["id"] if first else None
    if payload.learning_difficulty_note and payload.learning_difficulty_note.strip():
        state["note"] = payload.learning_difficulty_note.strip()

    abandon_open_sessions(db, user.id)
    s = AssessmentSessionDB(
        user_id=user.id, kind="adaptive", mode=target["mode"], grade_level=target["grade"], subject=target["subject"],
        chapter_id=target["chapter_id"], concept_id=target["concept_id"], questions=pool, state=state,
    )
    db.add(s)
    db.commit()
    return _view(s)


@router.get("/diagnostic/adaptive/{session_id}")
def get_adaptive(session_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Current question and progress (lets the student resume after a page reload)."""
    return _view(_session(db, user, session_id))


@router.post("/diagnostic/adaptive/{session_id}/answer")
def answer_adaptive(
    session_id: str,
    payload: AdaptiveAnswerRequest,
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Records the answer to the current question and returns the next one (no right/wrong feedback mid-test)."""
    s = _session(db, user, session_id)
    _ensure_open(s)
    state = copy.deepcopy(s.state or {})
    if state.get("done"):
        raise HTTPException(status_code=409, detail="All questions answered; finish the session")
    if payload.question_id != state.get("current"):
        raise HTTPException(status_code=409, detail="That is not the current question")

    qdict = _question(s, payload.question_id)
    is_correct, option = grade(Question(**qdict), payload.selected_option_id)
    adaptive.record_answer(state, qdict, option.id, is_correct, payload.time_spent_seconds, payload.answer_changes, payload.hint_used)
    if payload.answer_changes and any(o["id"] == payload.first_selected_option_id for o in qdict.get("options", [])):
        state["answers"][-1]["first_selected_option_id"] = payload.first_selected_option_id

    pool = s.questions or []
    if adaptive.should_stop(pool, state):
        state["done"], state["current"] = True, None
    else:
        nxt = adaptive.pick_next(pool, state)
        state["current"] = nxt["id"] if nxt else None
        state["done"] = nxt is None
    # Compare the served question in the database so a stale tab cannot overwrite newer evidence.
    saved = db.query(AssessmentSessionDB).filter(
        AssessmentSessionDB.id == s.id, AssessmentSessionDB.status == "open",
        AssessmentSessionDB.state["current"].as_string() == payload.question_id,
    ).update({"state": state}, synchronize_session=False)
    if saved != 1:
        db.rollback()
        raise HTTPException(409, "This question has already been answered. Reload the test.")
    db.commit()
    db.refresh(s)
    return _view(s)


@router.post("/diagnostic/adaptive/{session_id}/finish", response_model=PipelineResponse)
def finish_adaptive(session_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Runs the full diagnosis on the answers given so far."""
    s = _session(db, user, session_id)
    _ensure_open(s)
    answers = (s.state or {}).get("answers", [])
    if len(answers) < MIN_TO_FINISH:
        raise HTTPException(status_code=422, detail=f"Answer at least {MIN_TO_FINISH} questions before finishing")
    evidence = [
        QuestionTelemetry(
            question_id=a["question_id"], selected_option_id=a["selected_option_id"],
            time_spent_seconds=a["time_spent_seconds"], answer_changes=a["answer_changes"],
            first_selected_option_id=a.get("first_selected_option_id"), hint_used=bool(a.get("hint_used")),
        )
        for a in answers
    ]
    submission = AssessmentSubmission(
        session_id=s.id, assessment_id=f"adaptive_{s.chapter_id or s.concept_id or 'general'}",
        diagnostic_mode=s.mode, evidence_list=evidence, learning_difficulty_note=(s.state or {}).get("note"),
    )
    return run_evaluation(db, user, evidence, s, submission)
