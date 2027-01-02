from collections import Counter, defaultdict
from datetime import timedelta
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import class_reports, in_scope, require_admin, require_staff
from app.core.config import settings
from app.core.database import get_db, iso, utcnow
from app.models.db_models import DiagnosticReportDB, SchoolDB, UserDB
from app.models.schemas import ModeratorApprovalRequest, ModeratorQueueItem, ModeratorSettingsRequest
from app.services.cognitive import session_quality, skill_evidence

router = APIRouter(tags=["moderator"])


def _school(db: Session, user: UserDB):
    if user.school_id:
        school = db.query(SchoolDB).filter_by(id=user.school_id).first()
        if school:
            return school
    return None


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
    q = class_reports(db, user, class_id)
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
        checked = rep.teacher_validation
        sample = {key: checked[key] for key in ("matched", "compared", "skipped")} if checked else None
        eligible = pending and not checked and bool(gap_names)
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
                validation=sample,
                can_validate=eligible,
                escalated=bool(pending and rep.created_at and utcnow() >= rep.created_at + timedelta(days=sla_days + 1)),
                ai_summary="" if eligible else ai_summary,
                detected_gap="" if eligible else detected_gap,
                teacher_remarks=rep.teacher_remarks or "",
                dispatched_at=iso(rep.dispatched_at),
            )
        )
    # Surface old pending work first. Released items retain their newest-first order.
    return sorted(queue, key=lambda item: (0, item.submitted_at) if item.status == "PENDING" else (1, ""))


class Judgements(BaseModel):
    skills: Dict[str, Literal["gap", "ok", "unsure"]] = Field(default_factory=dict, max_length=5)
    topics: Dict[str, Literal["gap", "ok", "unsure"]] = Field(min_length=1, max_length=100)
    mastery: dict[str, bool] = Field(default_factory=dict, max_length=100)


def _pending(db, user, report_id):
    rep = class_reports(db, user, None).filter(DiagnosticReportDB.id == report_id).first()
    if not rep:
        raise HTTPException(404, "Report not found")
    if rep.teacher_validation or rep.moderator_status != "PENDING_REVIEW":
        raise HTTPException(409, "This report was already checked or released. Refresh the queue.")
    return rep


def _review_topics(rep):
    return {d["concept_id"]: d for d in rep.diagnoses_matrix or [] if isinstance(d, dict) and d.get("concept_id")}


@router.get("/moderator/validation/{report_id}")
def review_evidence(report_id: str, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    """Show answer evidence without predictions, model ranking, rationales or student photos."""
    from app.api.reports import _graded_items
    rep = _pending(db, user, report_id)
    topics = _review_topics(rep)
    items = _graded_items(db, rep.attempt)
    written = (rep.reasoning or {}).get("answers", {})
    return {"skills": sorted({a["bloom_level"] for a in items if a.get("bloom_level") and a.get("bloom_level") != "create"}),
            "topics": [
        {"id": cid, "name": d.get("concept_name") or cid,
         "answers": [{"written": written.get(a["question_id"]),
                      **{k: a.get(k) for k in ("prompt", "bloom_level", "selected_text", "correct_text", "is_correct",
                                              "unsure", "hint_used", "time_spent_seconds", "validation_issue")}}
                     for a in items if a["question_id"] in (d.get("supporting_question_ids") or [])]}
        for cid, d in sorted(topics.items())]}


@router.post("/moderator/validation/{report_id}")
def validate_report(report_id: str, payload: Judgements, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    """One teacher comparison per report, separate from release. Never treat abstention as agreement."""
    rep = _pending(db, user, report_id)
    topics = _review_topics(rep)
    if topics.keys() != payload.topics.keys():
        raise HTTPException(422, "Judge each topic in this test once.")
    if any(cid not in topics or payload.topics[cid] == "unsure" or (value and payload.topics[cid] != "ok")
           for cid, value in payload.mastery.items()):
        raise HTTPException(422, "Rate mastery only for reviewed topics with consistent evidence.")
    results = []
    for cid, d in sorted(topics.items()):
        status = d.get("status")
        model = {"weak": "gap", "developing": "ok", "mastered": "ok"}.get(status, "unsure")
        teacher = payload.topics[cid]
        agree = None if "unsure" in (model, teacher) else model == teacher
        results.append({"id": cid, "name": d.get("concept_name") or cid, "teacher": teacher, "model": model, "agree": agree})
    skills = []
    if payload.skills:
        from app.api.reports import _graded_items
        items = _graded_items(db, rep.attempt)
        levels = {x["key"]: x for x in skill_evidence(items, session_quality(items)["doubtful"])}
        for skill, teacher in payload.skills.items():
            if skill not in levels or skill == "create":
                raise HTTPException(422, "Only assess skills present on this paper.")
            evidence = levels[skill]
            predicted = {"strong": "ok", "practice": "gap"}.get(evidence["status"], "unsure")
            skills.append({"id": skill, "teacher": teacher, "model": predicted,
                           "agree": None if "unsure" in (teacher, predicted) else teacher == predicted})
    compared = sum(r["agree"] is not None for r in results)
    result = {"matched": sum(r["agree"] is True for r in results), "compared": compared,
              "skipped": len(results) - compared, "results": results, "skills": skills}
    updated = db.query(DiagnosticReportDB).filter(
        DiagnosticReportDB.id == report_id, DiagnosticReportDB.teacher_validation.is_(None),
        DiagnosticReportDB.moderator_status == "PENDING_REVIEW").update(
            {"teacher_validation": {**result, "mastery": payload.mastery, "school_id": user.school_id, "reviewer_id": user.id, "checked_at": iso(utcnow())}},
            synchronize_session=False)
    if not updated:
        db.rollback()
        raise HTTPException(409, "Another reviewer has checked or released this report.")
    db.commit()
    return result


@router.post("/moderator/approve/{report_id}")
def approve_moderator_report(
    report_id: str,
    payload: ModeratorApprovalRequest,
    reviewer: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """Approves a report, records teacher remarks and dispatches it to student and parent."""
    report = class_reports(db, reviewer, None).filter_by(id=report_id).first()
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


def comparison_metrics(rows):
    """Gap positive, teacher as reference. Neither party's abstention is a match."""
    counts = Counter((r.get("teacher"), r.get("model")) for r in rows)
    tp, tn = counts["gap", "gap"], counts["ok", "ok"]
    fp, fn = counts["ok", "gap"], counts["gap", "ok"]
    n = tp + tn + fp + fn
    return {"compared": n, "inconclusive": len(rows) - n, "both_gap": tp, "both_ok": tn,
            "missed": fn, "extra": fp, "agreement": round(100 * (tp + tn) / n, 1) if n else None,
            "precision": round(100 * tp / (tp + fp), 1) if tp + fp else None,
            "recall": round(100 * tp / (tp + fn), 1) if tp + fn else None}


@router.get("/moderator/benchmark")
def benchmark(class_id: Optional[str] = None, user=Depends(require_staff), db: Session = Depends(get_db)):
    r = DiagnosticReportDB
    reports = class_reports(db, user, class_id).filter(r.teacher_validation.isnot(None)).with_entities(
        r.grade_level, r.subject, r.student_id, r.teacher_validation)
    subjects, skills = defaultdict(list), defaultdict(list)
    topics, students, reviewers = [], set(), set()
    n = 0
    for grade, subject, sid, review in reports:
        if not review or review.get("school_id") != user.school_id or not review.get("reviewer_id"):
            continue
        n += 1
        students.add(sid)
        reviewers.add(review["reviewer_id"])
        decisions = review.get("results") or []
        topics.extend(decisions)
        subjects[f"Grade {grade} · {subject}"].extend(decisions)
        for item in review.get("skills") or []:
            skills[item["id"]].append(item)
    return {"reports": n, "students": len(students), "reviewers": len(reviewers),
            "topics": comparison_metrics(topics),
            "subjects": {k: comparison_metrics(v) for k, v in sorted(subjects.items())},
            "skills": {k: comparison_metrics(v) for k, v in sorted(skills.items())}}
