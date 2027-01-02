"""Delayed tests and teacher evaluation of students' reasoning."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy.orm import Session

from app.api.deps import class_reports, require_roles, require_staff
from app.core.database import get_db, iso, utcnow
from app.models.db_models import DiagnosticReportDB, RetentionCheckDB
from app.services.retention import check_view, start_check

router = APIRouter(tags=["learning evidence"])
student = require_roles("STUDENT")


@router.get("/retention")
def my_checks(user=Depends(student), db: Session = Depends(get_db)):
    now = utcnow()
    r, c = DiagnosticReportDB, RetentionCheckDB
    pending = db.query(c, r.subject, r.created_at).join(r, c.source_id == r.id).filter(
        r.student_id == user.id, c.result_id.is_(None)).order_by(c.due_at)
    return [{**view, "subject": subject, "tested_at": iso(created)}
            for row, subject, created in pending if (view := check_view(row, now))["status"] != "missed"]


@router.post("/retention/{check_id}/start")
def open_check(check_id: str, user=Depends(student), db: Session = Depends(get_db)):
    return start_check(db, user, check_id)


class StepReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    scores: list[StrictInt | None] = Field(min_length=1, max_length=3)
    feedback: str = Field(min_length=3, max_length=1000)


class Review(BaseModel):
    answers: dict[str, StepReview] = Field(min_length=1, max_length=4)


@router.post("/report/{report_id}/reasoning")
def mark_steps(report_id: str, body: Review, user=Depends(require_staff), db: Session = Depends(get_db)):
    report = class_reports(db, user, None).filter_by(id=report_id).with_for_update().first()
    if not report or not report.reasoning or report.student_id == user.id:
        raise HTTPException(404, "Written steps not found")
    if "review" in report.reasoning:
        raise HTTPException(409, "These steps were already marked.")
    answers = report.reasoning["answers"]
    if answers.keys() != body.answers.keys():
        raise HTTPException(422, "Review each submitted answer.")
    for qid, review in body.answers.items():
        steps = answers[qid]["steps"]
        if len(steps) != len(review.scores) or any(
            (score not in (0, 1, 2) if step else score is not None)
            for score, step in zip(review.scores, steps, strict=True)
        ):
            raise HTTPException(422, "Score only submitted steps from 0 to 2.")
    report.reasoning = {**report.reasoning, "review": body.model_dump()["answers"],
                        "reviewer": user.id, "reviewed_at": iso(utcnow())}
    db.commit()
    return {"saved": True}
