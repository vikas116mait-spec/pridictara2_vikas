from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import in_scope, require_admin, require_staff, student_ids_in_scope
from app.core.config import settings
from app.core.database import get_db, iso, utcnow
from app.models.db_models import DiagnosticReportDB, SchoolDB, UserDB
from app.models.schemas import ModeratorApprovalRequest, ModeratorQueueItem, ModeratorSettingsRequest

router = APIRouter(tags=["moderator"])


def _school(db: Session, user: UserDB):
    if user.school_id:
        school = db.query(SchoolDB).filter_by(id=user.school_id).first()
        if school:
            return school
    return db.query(SchoolDB).first()


@router.get("/moderator/settings")
def get_moderator_settings(user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    school = _school(db, user)
    return {
        "moderator_enabled": school.moderator_enabled_default if school else settings.DEFAULT_MODERATOR_ENABLED,
        "sla_days": school.moderator_sla_days if school else settings.MODERATOR_SLA_DAYS,
    }


@router.post("/moderator/settings")
def update_moderator_settings(
    payload: ModeratorSettingsRequest, user: UserDB = Depends(require_admin), db: Session = Depends(get_db)
):
    school = _school(db, user)
    if not school:
        raise HTTPException(status_code=404, detail="No school configured")
    school.moderator_enabled_default = payload.moderator_enabled
    if payload.sla_days is not None:
        school.moderator_sla_days = payload.sla_days
    db.commit()
    return {"moderator_enabled": school.moderator_enabled_default, "sla_days": school.moderator_sla_days}


def _sla_text(created_at, sla_days: int, pending: bool) -> str:
    if not pending:
        return "Dispatched"
    if not created_at:
        return f"Within SLA ({sla_days}-day target)"
    remaining = created_at + timedelta(days=sla_days) - utcnow()
    if remaining.total_seconds() < 0:
        overdue_hours = int(-remaining.total_seconds() // 3600)
        if overdue_hours < 24:
            return f"Overdue by {max(overdue_hours, 1)} hour(s)"
        return f"Overdue by {overdue_hours // 24} day(s)"
    hours = int(remaining.total_seconds() // 3600)
    return f"{hours // 24}d {hours % 24}h remaining ({sla_days}-day target)"


@router.get("/moderator/queue", response_model=List[ModeratorQueueItem])
def get_moderator_queue(
    class_id: Optional[str] = Query(None, max_length=36), user: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """Diagnostic reports awaiting (or past) teacher review."""
    school = _school(db, user)
    sla_days = school.moderator_sla_days if school else settings.MODERATOR_SLA_DAYS
    q = db.query(DiagnosticReportDB)
    scope = student_ids_in_scope(db, user, class_id)
    if scope is not None:
        q = q.filter(DiagnosticReportDB.student_id.in_(scope))
    reports = q.order_by(DiagnosticReportDB.created_at.desc()).all()

    queue: List[ModeratorQueueItem] = []
    for rep in reports:
        pending = rep.moderator_status not in ("APPROVED", "AUTO_DISPATCHED")
        gaps = rep.prerequisite_gaps or rep.weak_concepts or []
        diagnoses = rep.diagnoses_matrix or []
        gap_names = {d.get("concept_id"): d.get("concept_name") for d in diagnoses if isinstance(d, dict)}
        detected_gap = gap_names.get(gaps[0], str(gaps[0]).replace("_", " ").title()) if gaps else "None detected"
        ai_summary = next(
            (d["reason"] for d in diagnoses if isinstance(d, dict) and d.get("reason")),
            "Diagnostic evaluation complete.",
        )
        queue.append(
            ModeratorQueueItem(
                id=rep.id,
                attempt_id=rep.attempt_id,
                student_id=rep.student_id,
                student_name=rep.student_name or "Student",
                grade=f"Grade {rep.grade_level}" if rep.grade_level else "—",
                subject=rep.subject or "—",
                submitted_at=iso(rep.created_at) or "",
                sla_remaining=_sla_text(rep.created_at, sla_days, pending),
                status="PENDING" if pending else "APPROVED",
                ai_summary=ai_summary,
                detected_gap=detected_gap,
                teacher_remarks=rep.teacher_remarks or "",
                dispatched_at=iso(rep.dispatched_at),
            )
        )
    return queue


@router.post("/moderator/approve/{report_id}")
def approve_moderator_report(
    report_id: str,
    payload: ModeratorApprovalRequest,
    reviewer: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """Approves a report, records teacher remarks and dispatches it to student and parent."""
    report = db.query(DiagnosticReportDB).filter_by(id=report_id).first()
    if not report or not report.student_id or not in_scope(db, reviewer, report.student_id):
        raise HTTPException(status_code=404, detail="Report not found")
    report.moderator_status = "APPROVED"
    if payload.teacher_remarks:
        report.teacher_remarks = payload.teacher_remarks
    report.dispatched_at = utcnow()
    db.commit()
    return {
        "status": "APPROVED",
        "report_id": report.id,
        "dispatched_at": iso(report.dispatched_at),
        "message": "Report approved and dispatched to student and parent portal.",
    }
