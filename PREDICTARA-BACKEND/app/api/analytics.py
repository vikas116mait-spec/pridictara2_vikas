from collections import defaultdict
from datetime import timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session, contains_eager

from app.api.deps import (
    activity_topics,
    activity_visible,
    class_reports,
    ensure_can_view_student,
    get_current_user,
    report_visible,
    require_admin,
    require_staff,
    school_user_ids,
    student_ids_in_scope,
)
from app.core.config import settings
from app.core.database import get_db, iso, utcnow
from app.models.db_models import (
    AssessmentAttemptDB,
    DiagnosticReportDB,
    ModuleCompletionDB,
    PracticeAttemptDB,
    SchoolDB,
    UserDB,
)
from app.services.gemini_service import gemini_service
from app.services.graph import canonical_id, chapter_concepts
from app.services.measurement import comparison_key, scoped_accuracy

router = APIRouter(tags=["analytics"])


def _scores(report: DiagnosticReportDB) -> Dict[str, dict]:
    out = {}
    for d in report.diagnoses_matrix or []:
        if isinstance(d, dict) and d.get("concept_id"):
            out[canonical_id(d["concept_id"])] = {
                "score": d.get("score", 0), "name": d.get("concept_name", d["concept_id"]), "status": d.get("status"), "evidence": d.get("evidence_status")}
    return out


@router.get("/analytics/student/{student_id}/progress")
def student_progress(student_id: str, viewer: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Mastery over time: accuracy per assessment and a score series per concept."""
    ensure_can_view_student(db, viewer, student_id)
    rows = (
        db.query(DiagnosticReportDB, AssessmentAttemptDB.is_reassessment)
        .join(AssessmentAttemptDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
        .options(contains_eager(DiagnosticReportDB.attempt))
        .filter(DiagnosticReportDB.student_id == student_id, report_visible(db, viewer))
        .order_by(DiagnosticReportDB.created_at.asc())
        .all()
    )
    timeline: List[dict] = []
    series: Dict[str, dict] = {}
    for rep, is_reassessment in rows:
        scores = _scores(rep)
        timeline.append({
            "report_id": rep.id,
            "date": iso(rep.created_at),
            "subject": rep.subject,
            "accuracy": (rep.evidence_summary or {}).get("accuracy"),
            "questions": (rep.evidence_summary or {}).get("total_questions"),
            "risk_level": (rep.risk_prediction or {}).get("overall_risk_level"),
            "is_reassessment": bool(is_reassessment),
            "first_attempt_accuracy": (rep.evidence_summary or {}).get("first_attempt_accuracy"),
            "weak_concepts": rep.weak_concepts or [],
        })
        for cid, info in scores.items():
            entry = series.setdefault(cid, {"concept_id": cid, "concept_name": info["name"], "points": []})
            entry["points"].append({"date": iso(rep.created_at), "score": info["score"], "status": info["status"]})

    concepts = []
    for entry in series.values():
        pts = entry["points"]
        entry["latest"] = pts[-1]["score"]
        entry["change"] = round(pts[-1]["score"] - pts[0]["score"], 2) if len(pts) > 1 else None
        concepts.append(entry)
    concepts.sort(key=lambda c: c["latest"])

    latest_scope = comparison_key(rows[-1][0]) if rows else None
    accuracies = [t["accuracy"] for t, (rep, _) in zip(timeline, rows, strict=True)
                  if t["accuracy"] is not None and comparison_key(rep) == latest_scope]
    return {
        "student_id": student_id,
        "assessments": len(timeline),
        "timeline": timeline,
        "concepts": concepts,
        "summary": {
            "first_accuracy": accuracies[0] if accuracies else None,
            "latest_accuracy": accuracies[-1] if accuracies else None,
            "accuracy_change": round(accuracies[-1] - accuracies[0], 2) if len(accuracies) > 1 else None,
            # Uses the diagnosis verdict, which applies each concept's own mastery threshold.
            "mastered_concepts": sum(1 for c in concepts if c["points"][-1]["status"] == "mastered"),
            "concepts_tracked": len(concepts),
        },
    }


@router.get("/analytics/class/heatmap")
def class_heatmap(
    subject: Optional[str] = Query(None),
    grade: Optional[int] = Query(None, ge=1, le=12),
    chapter_id: Optional[str] = Query(None, description="Only this chapter's concepts"),
    class_id: Optional[str] = Query(None, max_length=36, description="Only this class's students"),
    staff: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """Students x concepts matrix of the latest mastery score per student (optionally for one chapter)."""
    only = None
    if chapter_id and chapter_id.lower() != "all":
        only = {c.id for c in chapter_concepts(db, chapter_id)}
    q = class_reports(db, staff, class_id)
    if subject and subject.lower() != "all":
        q = q.filter(DiagnosticReportDB.subject.ilike(f"%{subject}%"))
    if grade is not None:
        q = q.filter(DiagnosticReportDB.grade_level == grade)

    # Latest score per (student, concept), walking reports newest first.
    measured = {}
    latest: Dict[str, Dict[str, float]] = defaultdict(dict)
    names: Dict[str, str] = {}
    students: Dict[str, str] = {}
    for rep in q.order_by(DiagnosticReportDB.created_at.desc()).all():
        if not rep.student_id:
            continue
        scores = {cid: info for cid, info in _scores(rep).items() if only is None or cid in only}
        if not scores:
            continue
        students.setdefault(rep.student_id, rep.student_name or "Student")
        for cid, info in scores.items():
            names.setdefault(cid, info["name"])
            measured.setdefault((rep.student_id, cid), {"status": info["status"], "evidence": info["evidence"], "date": iso(rep.created_at)})
            latest[rep.student_id].setdefault(cid, info["score"])

    concept_ids = sorted(names, key=lambda c: sum(latest[s].get(c, 1) for s in students) / max(len(students), 1))
    return {
        "students": [{"id": sid, "name": students[sid]} for sid in sorted(students, key=lambda s: students[s])],
        "concepts": [{"id": cid, "name": names[cid]} for cid in concept_ids],
        "cells": [
            {"student_id": sid, "concept_id": cid, "score": score, **measured[sid, cid]}
            for sid, row in latest.items()
            for cid, score in row.items()
        ],
        "class_average": {
            cid: round(sum(latest[s][cid] for s in students if cid in latest[s])
                       / max(sum(1 for s in students if cid in latest[s]), 1), 2)
            for cid in concept_ids
        },
    }


@router.get("/analytics/class/trends")
def class_trends(
    subject: Optional[str] = Query(None),
    grade: Optional[int] = Query(None, ge=1, le=12),
    chapter_id: Optional[str] = Query(None),
    weeks: int = Query(8, ge=1, le=52),
    class_id: Optional[str] = Query(None, max_length=36),
    staff: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """Weekly evaluations, average accuracy, practice accuracy and module completions."""
    now = utcnow()
    # Buckets end at tomorrow 00:00 so the most recent week includes today.
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    start = tomorrow - timedelta(weeks=weeks)
    scope = student_ids_in_scope(db, staff, class_id)

    rq = class_reports(db, staff, class_id).filter(DiagnosticReportDB.created_at >= start)
    pq = db.query(PracticeAttemptDB).filter(PracticeAttemptDB.created_at >= start)
    mq = db.query(ModuleCompletionDB).filter(ModuleCompletionDB.completed_at >= start)
    only = ({c.id for c in chapter_concepts(db, chapter_id)}
            if chapter_id and chapter_id.lower() != "all" else None)
    if grade is not None:
        rq = rq.filter(DiagnosticReportDB.grade_level == grade)
    if subject and subject.lower() != "all":
        rq = rq.filter(DiagnosticReportDB.subject.ilike(f"%{subject}%"))
    topics = activity_topics(db, staff, class_id, grade, subject, only)
    pq = pq.filter(PracticeAttemptDB.user_id.in_(scope), activity_visible(db, staff, PracticeAttemptDB.user_id, PracticeAttemptDB.concept_id))
    mq = mq.filter(ModuleCompletionDB.user_id.in_(scope), activity_visible(db, staff, ModuleCompletionDB.user_id, ModuleCompletionDB.concept_id))

    buckets = []
    for i in range(weeks):
        b_start = start + timedelta(weeks=i)
        buckets.append({"week_start": b_start.date().isoformat(), "_start": b_start, "_end": b_start + timedelta(weeks=1),
                        "evaluations": 0, "_acc": [], "practice_attempts": 0, "_pc": 0, "modules_completed": 0})

    def bucket(dt):
        for b in buckets:
            if dt and b["_start"] <= dt < b["_end"]:
                return b
        return None

    for r in rq:
        if only is not None and not only.intersection(_scores(r)):
            continue
        b = bucket(r.created_at)
        if b:
            b["evaluations"] += 1
            acc = scoped_accuracy(r, only)
            if acc is not None:
                b["_acc"].append(acc)
    for p in pq:
        if topics is not None and canonical_id(p.concept_id) not in topics:
            continue
        b = bucket(p.created_at)
        if b:
            b["practice_attempts"] += 1
            b["_pc"] += 1 if p.is_correct else 0
    for m in mq:
        if topics is not None and canonical_id(m.concept_id) not in topics:
            continue
        b = bucket(m.completed_at)
        if b and m.status == "completed":
            b["modules_completed"] += 1

    out = []
    for b in buckets:
        out.append({
            "week_start": b["week_start"],
            "evaluations": b["evaluations"],
            "avg_accuracy": round(sum(b["_acc"]) / len(b["_acc"]), 2) if b["_acc"] else None,
            "practice_attempts": b["practice_attempts"],
            "practice_accuracy": round(b["_pc"] / b["practice_attempts"], 2) if b["practice_attempts"] else None,
            "modules_completed": b["modules_completed"],
        })
    return {"weeks": out}


@router.get("/analytics/overview")
def admin_overview(admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    """School-level counts for the admin home page."""
    scope = school_user_ids(db, admin)
    uq = db.query(UserDB.role, func.count(UserDB.id))
    rq = db.query(DiagnosticReportDB)
    if scope is not None:
        uq = uq.filter(UserDB.id.in_(scope))
    rq = rq.filter(DiagnosticReportDB.student_id.in_(student_ids_in_scope(db, admin)))
    by_role = dict(uq.group_by(UserDB.role).all())

    school = db.query(SchoolDB).filter_by(id=admin.school_id).first() if admin.school_id else db.query(SchoolDB).first()
    sla_days = school.moderator_sla_days if school else settings.MODERATOR_SLA_DAYS
    pending = rq.filter(DiagnosticReportDB.moderator_status == "PENDING_REVIEW").all()
    overdue = sum(1 for r in pending if r.created_at and r.created_at < utcnow() - timedelta(days=sla_days))
    week_ago = utcnow() - timedelta(days=7)
    ai = gemini_service.get_stats()
    return {
        "school": {"id": school.id, "name": school.name, "code": school.code} if school else None,
        "users_by_role": {r: by_role.get(r, 0) for r in ("STUDENT", "TEACHER", "PARENT", "ADMIN")},
        "reports_total": rq.count(),
        "reports_this_week": rq.filter(DiagnosticReportDB.created_at >= week_ago).count(),
        "pending_reviews": len(pending),
        "overdue_reviews": overdue,
        "sla_days": sla_days,
        "ai": {k: ai[k] for k in ("api_key_configured", "model", "successful_calls", "fallbacks_served",
                                  "remaining_calls_today", "cooldown_active", "last_error")},
    }
