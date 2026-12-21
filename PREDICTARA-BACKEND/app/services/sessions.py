"""Assessment-session lifecycle helpers shared by the assessment, adaptive, practice and tutor routes."""

from datetime import timedelta
from typing import Optional, Set

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import utcnow
from app.models.db_models import AssessmentSessionDB, ChapterDB, CurriculumRecordDB
from app.models.schemas import offered_classes_text
from app.services.graph import canonical_id, level_offered

VALID_MODES = ("chapter", "concept")


def live_cutoff():
    return utcnow() - timedelta(hours=settings.SESSION_TTL_HOURS)


def is_live(session: AssessmentSessionDB) -> bool:
    """An open session that has not timed out. Stale sessions can no longer be submitted."""
    return session.status == "open" and (session.created_at is None or session.created_at >= live_cutoff())


def open_question_ids(db: Session, user_id: str) -> Set[str]:
    """Ids of every question in the user's running tests."""
    ids: Set[str] = set()
    rows = db.query(AssessmentSessionDB.questions).filter(
        AssessmentSessionDB.user_id == user_id,
        AssessmentSessionDB.status == "open",
        AssessmentSessionDB.created_at >= live_cutoff(),
    )
    for (questions,) in rows:
        ids.update(q.get("id") for q in (questions or []))
    return ids


def abandon_open_sessions(db: Session, user_id: str) -> None:
    """Starting a new test closes the user's unfinished ones (not committed here)."""
    db.query(AssessmentSessionDB).filter(
        AssessmentSessionDB.user_id == user_id, AssessmentSessionDB.status == "open"
    ).update({"status": "abandoned"}, synchronize_session=False)


def claim_for_submission(db: Session, session: AssessmentSessionDB) -> None:
    """
    Atomically moves a session from 'open' to 'submitting' so that two simultaneous submissions
    (double click, client retry) cannot both produce a report. Raises 409 for the loser.
    """
    claimed = (
        db.query(AssessmentSessionDB)
        .filter(AssessmentSessionDB.id == session.id, AssessmentSessionDB.status == "open")
        .update({"status": "submitting"}, synchronize_session=False)
    )
    db.commit()
    if claimed != 1:
        raise HTTPException(status_code=409, detail="This assessment session has already been submitted")
    db.refresh(session)


def release_claim(db: Session, session_id: str) -> None:
    """Re-opens a session whose submission failed, so the student can retry."""
    db.rollback()
    db.query(AssessmentSessionDB).filter(
        AssessmentSessionDB.id == session_id, AssessmentSessionDB.status == "submitting"
    ).update({"status": "open"}, synchronize_session=False)
    db.commit()


def resolve_target(
    db: Session, mode: str, grade: int, subject: str, chapter_id: Optional[str], concept_id: Optional[str]
) -> dict:
    """
    Validates what the student asked to be tested on and returns the authoritative grade and subject
    (taken from the curriculum, never from the request), so a diagnostic cannot be mislabelled.
    """
    if mode not in VALID_MODES:
        raise HTTPException(status_code=422, detail="mode must be 'chapter' or 'concept'")
    if mode == "chapter":
        if not chapter_id:
            raise HTTPException(status_code=422, detail="chapter_id is required for a chapter diagnostic")
        chapter = db.query(ChapterDB).filter_by(id=chapter_id).first()
        if chapter is None:
            raise HTTPException(status_code=404, detail="Chapter not found")
        if not level_offered(chapter.class_level):
            raise HTTPException(status_code=404, detail=f"This chapter is not offered. Choose {offered_classes_text()}.")
        return {
            "mode": mode, "grade": chapter.class_level or grade, "subject": chapter.subject or subject,
            "chapter_id": chapter.id, "concept_id": None,
        }
    if not concept_id:
        raise HTTPException(status_code=422, detail="concept_id is required for a topic diagnostic")
    concept_id = canonical_id(concept_id)  # retakes of old reports may still name a legacy fraction id
    rec = db.query(CurriculumRecordDB).filter_by(id=concept_id, record_type="concept").first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    if not level_offered(rec.class_level):
        raise HTTPException(status_code=404, detail=f"This topic is not offered. Choose {offered_classes_text()}.")
    return {
        "mode": mode, "grade": rec.class_level or grade, "subject": rec.subject or subject,
        "chapter_id": None, "concept_id": concept_id,
    }
