from datetime import timedelta
from typing import Any, Dict, List, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    activity_topics,
    activity_visible,
    class_reports,
    ensure_teaches_topic,
    in_scope,
    report_visible,
    reports_for_topic,
    require_staff,
    student_ids_in_scope,
)
from app.core.database import get_db, iso, utcnow
from app.models.db_models import (
    AssessmentAttemptDB,
    ChapterDB,
    DiagnosticReportDB,
    ModuleCompletionDB,
    PracticeAttemptDB,
    TeacherInterventionDB,
    UserDB,
)
from app.models.schemas import TeacherInterventionRequest
from app.services.graph import canonical_id, chapter_concepts
from app.services.measurement import comparison_key, gap_state, scoped_accuracy

router = APIRouter(tags=["teacher"])


RISK_ORDER = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "LOW": 3}


def _intervention_dict(iv: TeacherInterventionDB, measurement: Optional[dict] = None, names: Optional[Dict[str, str]] = None) -> dict:
    """
    An intervention with its outcome. "mastery_after" is what the teacher recorded, or failing that the student's
    first measured score for the concept after the intervention, so improvement is tracked without extra typing.
    """
    after = iv.mastery_after if iv.mastery_after is not None else (measurement or {}).get("score")
    concept = canonical_id(iv.recommended_module_id[4:]) if (iv.recommended_module_id or "").startswith("mod_") else None
    return {
        "id": iv.id,
        "student_id": iv.student_id,
        "student_name": iv.student_name,
        "teacher_id": iv.teacher_id,
        "teacher_name": iv.teacher_name,
        "concept_id": iv.concept_id,
        "report_id": iv.report_id,
        "observation": iv.observation,
        "action_taken": iv.action_taken,
        "recommended_module_id": iv.recommended_module_id,
        "recommended_module_name": (names or {}).get(concept) if concept else None,
        "measurement": measurement,
        "mastery_before": iv.mastery_before,
        "mastery_after": after,
        "mastery_after_source": "teacher" if iv.mastery_after is not None else ("measured" if after is not None else None),
        "improvement": round(after - iv.mastery_before, 2) if after is not None and iv.mastery_before is not None else None,
        "created_at": iso(iv.created_at),
    }


def _diagnoses(rep: DiagnosticReportDB, only: Optional[Set[str]] = None) -> List[dict]:
    """A report's per-concept results with CIG concept ids, optionally limited to one chapter's concepts."""
    out = []
    for d in rep.diagnoses_matrix or []:
        if isinstance(d, dict) and d.get("concept_id"):
            cid = canonical_id(d["concept_id"])
            if only is None or cid in only:
                out.append({**d, "concept_id": cid})
    return out


def _scoped_reports(db: Session, staff: UserDB, subject: Optional[str], grade: Optional[int],
                    class_id: Optional[str] = None) -> List[DiagnosticReportDB]:
    """Reports of the students this staff member covers (optionally one class), newest first."""
    query = class_reports(db, staff, class_id).options(joinedload(DiagnosticReportDB.attempt))
    if subject and subject.lower() != "all":
        query = query.filter(DiagnosticReportDB.subject.ilike(f"%{subject}%"))
    if grade is not None:
        query = query.filter(DiagnosticReportDB.grade_level == grade)
    return query.order_by(DiagnosticReportDB.created_at.desc()).all()


def _chapter_scope(db: Session, chapter_id: Optional[str]) -> Optional[Set[str]]:
    if not chapter_id or chapter_id.lower() == "all":
        return None
    return {c.id for c in chapter_concepts(db, chapter_id)}


def _module_effectiveness(reports: List[DiagnosticReportDB], completions: List[ModuleCompletionDB], names: Dict[str, str]) -> List[dict]:
    """
    For each module: how many students finished it, and for those assessed on its concept both before and
    after finishing, how much their mastery changed.
    """
    history: Dict[tuple, List[tuple]] = {}
    for rep in reports:
        for d in _diagnoses(rep):
            if d.get("score") is not None and rep.created_at:
                history.setdefault((rep.student_id, d["concept_id"]), []).append((rep.created_at, float(d["score"])))
    rows: Dict[str, dict] = {}
    for c in completions:
        if c.status != "completed" or not c.completed_at:
            continue
        cid = canonical_id(c.concept_id)
        row = rows.setdefault(cid, {"completed": 0, "before": [], "after": []})
        row["completed"] += 1
        points = sorted(history.get((c.user_id, cid), []))
        before = [score for when, score in points if when <= c.completed_at]
        after = [score for when, score in points if when > c.completed_at]
        if before and after:
            row["before"].append(before[-1])
            row["after"].append(after[0])
    out = []
    for cid, row in rows.items():
        n = len(row["before"])
        avg_before = round(sum(row["before"]) / n, 2) if n else None
        avg_after = round(sum(row["after"]) / n, 2) if n else None
        out.append({
            "module_id": f"mod_{cid}",
            "concept_id": cid,
            "concept_name": names.get(cid, cid),
            "students_completed": row["completed"],
            "students_measured": n,
            "avg_mastery_before": avg_before,
            "avg_mastery_after": avg_after,
            "avg_change": round(avg_after - avg_before, 2) if n else None,
            "students_improved": sum(1 for b, a in zip(row["before"], row["after"], strict=True) if a > b),
        })
    return sorted(out, key=lambda r: (r["avg_change"] is None, -(r["avg_change"] or 0), -r["students_completed"]))


def _class_improvement(db: Session, reports: List[DiagnosticReportDB], only: Optional[Set[str]]) -> dict:
    """Class-level change: each student's first result against their latest, and what retakes measured."""
    by_student: Dict[str, List[DiagnosticReportDB]] = {}
    for rep in reversed(reports):  # oldest first
        if rep.student_id and (only is None or _diagnoses(rep, only)):
            by_student.setdefault(rep.student_id, []).append(rep)

    def accuracy(rep):
        return scoped_accuracy(rep, only)

    firsts, latests, improved = [], [], 0
    for reps in by_student.values():
        key = comparison_key(reps[-1])
        reps = [r for r in reps if comparison_key(r) == key]
        if len(reps) < 2 or accuracy(reps[0]) is None or accuracy(reps[-1]) is None:
            continue
        firsts.append(accuracy(reps[0]))
        latests.append(accuracy(reps[-1]))
        improved += 1 if accuracy(reps[-1]) > accuracy(reps[0]) else 0

    retake_ids = {
        rid for (rid,) in db.query(DiagnosticReportDB.id)
        .join(AssessmentAttemptDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
        .filter(AssessmentAttemptDB.is_reassessment.is_(True), DiagnosticReportDB.id.in_([r.id for r in reports] or [""]))
    }
    closed = sum(len(gap_state(history, only)[1]) for history in by_student.values())
    deltas, persisting = [], 0
    for rep in reports:
        if rep.id not in retake_ids:
            continue
        status = {d["concept_id"]: d for d in _diagnoses(rep, only)}
        for imp in rep.learning_impact or []:
            if not isinstance(imp, dict) or imp.get("is_projected", True):
                continue
            cid = canonical_id(imp.get("concept_id"))
            if cid not in status:
                continue
            deltas.append(float(imp.get("delta") or 0))
            if status[cid].get("persistent_gap"):
                persisting += 1
    n = len(firsts)
    return {
        "students_with_two_or_more": n,
        "students_improved": improved,
        "avg_first_accuracy": round(sum(firsts) / n, 2) if n else None,
        "avg_latest_accuracy": round(sum(latests) / n, 2) if n else None,
        "retakes": len(retake_ids),
        "concepts_remeasured": len(deltas),
        "avg_mastery_change_on_retake": round(sum(deltas) / len(deltas), 2) if deltas else None,
        "gaps_closed_on_retake": closed,
        "gaps_persisting_on_retake": persisting,
    }


@router.get("/teacher/analytics")
def get_teacher_learning_analytics(
    subject: Optional[str] = Query(None),
    grade: Optional[int] = Query(None, ge=1, le=12),
    chapter_id: Optional[str] = Query(None, description="Limit every figure to one chapter's concepts"),
    class_id: Optional[str] = Query(None, max_length=36, description="Only this class's students"),
    staff: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """
    Class-wide gaps, students needing intervention, recurring misconceptions, module effectiveness and
    diagnostic-versus-retake improvement, by subject, grade and chapter.
    """
    scope = student_ids_in_scope(db, staff, class_id)
    only = _chapter_scope(db, chapter_id)
    activities = activity_topics(db, staff, class_id, grade, subject, only)
    reports = _scoped_reports(db, staff, subject, grade, class_id)
    if only is not None:
        reports = [r for r in reports if _diagnoses(r, only)]

    concept_gap_counts: Dict[str, set] = {}
    misconception_counts: Dict[str, int] = {}
    cig_misconceptions: Dict[str, dict] = {}
    needing: List[Dict[str, Any]] = []
    seen_students = set()

    # A concept's most recent result per student decides whether it is still a gap, so a gap that was
    # closed in a later test stops counting.
    histories = {}
    for report in reversed(reports):
        histories.setdefault(report.student_id or report.student_name, []).append(report)
    open_by_student = {sid: gap_state(history, only)[0] for sid, history in histories.items()}
    for sid, gaps in open_by_student.items():
        for cid in gaps:
            concept_gap_counts.setdefault(cid, set()).add(sid)
    names: Dict[str, str] = {}
    for rep in reports:
        sid = rep.student_id or rep.student_name
        diagnoses = _diagnoses(rep, only)
        for d in diagnoses:
            names.setdefault(d["concept_id"], d.get("concept_name") or d["concept_id"])
            for m in d.get("candidate_misconceptions") or []:
                entry = cig_misconceptions.setdefault(m.get("id"), {
                    "id": m.get("id"), "misconception": m.get("name"), "follow_up": m.get("follow_up"), "students": set()})
                entry["students"].add(sid)
        if only is None:
            err = (rep.evidence_summary or {}).get("error_distribution", {})
            if isinstance(err, dict):
                for k, v in err.items():
                    misconception_counts[k] = misconception_counts.get(k, 0) + int(v or 0)
        else:
            for d in diagnoses:
                for k in d.get("error_patterns") or []:
                    misconception_counts[k] = misconception_counts.get(k, 0) + 1

        # Reports are newest first, so the first one seen per student is the latest.
        if sid in seen_students:
            continue
        seen_students.add(sid)
        risk = (rep.risk_prediction or {}).get("overall_risk_level", "LOW")
        weak = sorted(open_by_student.get(sid, set()))
        persistent = [d["concept_id"] for d in diagnoses if d.get("persistent_gap")]
        if (only is None and risk in ("MODERATE", "HIGH", "CRITICAL")) or weak or persistent:
            prescribed = [
                canonical_id(p.get("concept_id")) for p in (rep.prescription or [])
                if isinstance(p, dict) and p.get("concept_id")
            ]
            if only is not None:
                prescribed = [c for c in prescribed if c in only]
            for p in rep.prescription or []:
                if isinstance(p, dict) and p.get("concept_id"):
                    names.setdefault(canonical_id(p["concept_id"]), p.get("concept_name") or p["concept_id"])
            needing.append({
                "student_id": rep.student_id,
                "student_name": rep.student_name or "Student",
                "report_id": rep.id,
                "risk_level": risk,
                "weak_concepts": weak,
                "prerequisite_gaps": [canonical_id(c) for c in (rep.prerequisite_gaps or []) if only is None or canonical_id(c) in only],
                # Gaps that stayed open in a retake after practice: these need the teacher, not more practice.
                "persistent_gaps": persistent,
                "needs_further_intervention": bool(persistent),
                # Remedial modules to assign, prerequisites first (the order of the student's recovery path).
                "recommended_modules": [
                    {"module_id": f"mod_{c}", "concept_id": c, "concept_name": names.get(c, c)} for c in prescribed[:4]
                ],
                "created_at": iso(rep.created_at),
            })

    completions = db.query(ModuleCompletionDB).filter(ModuleCompletionDB.user_id.in_(scope),
        activity_visible(db, staff, ModuleCompletionDB.user_id, ModuleCompletionDB.concept_id)).all()
    if activities is not None:
        completions = [c for c in completions if canonical_id(c.concept_id) in activities]
    completed = sum(1 for c in completions if c.status == "completed")
    week_ago = utcnow() - timedelta(days=7)
    iv_q = db.query(TeacherInterventionDB).filter(TeacherInterventionDB.student_id.in_(scope),
        activity_visible(db, staff, TeacherInterventionDB.student_id, TeacherInterventionDB.concept_id),
        _own_intervention(staff))
    if activities is not None:
        iv_q = iv_q.filter(TeacherInterventionDB.concept_id.in_(activities))
    interventions = iv_q.order_by(TeacherInterventionDB.created_at.desc()).limit(20).all()
    needing.sort(key=lambda s: (not s["needs_further_intervention"], RISK_ORDER.get(s["risk_level"], 4)))

    return {
        "total_students_evaluated": len(seen_students),
        "total_reports": len(reports),
        "weekly_evaluations_count": sum(1 for r in reports if r.created_at and r.created_at >= week_ago),
        "module_completion_rate_percent": round(completed / len(completions) * 100, 1) if completions else 0.0,
        "completed_modules_total": completed,
        "class_concept_gaps": sorted(
            ({"concept": k, "concept_name": names.get(k, k), "student_count": len(v)}
             for k, v in concept_gap_counts.items()),
            key=lambda x: -x["student_count"],
        ),
        "recurring_misconceptions": sorted(
            ({"misconception": k, "occurrences": v} for k, v in misconception_counts.items()),
            key=lambda x: -x["occurrences"],
        ),
        # Candidate misconceptions from the CIG library, raised only after repeated errors on a concept.
        "candidate_misconceptions": sorted(
            ({"id": m["id"], "misconception": m["misconception"], "follow_up": m["follow_up"], "student_count": len(m["students"])}
             for m in cig_misconceptions.values()),
            key=lambda x: -x["student_count"],
        )[:8],
        "students_requiring_intervention": needing[:15],
        "recent_interventions": [_intervention_dict(iv, _mastery_since(db, staff, iv), names) for iv in interventions],
        "module_effectiveness": _module_effectiveness(reports, completions, names)[:12],
        "improvement": _class_improvement(db, reports, only),
    }


def _monday(dt):
    return (dt - timedelta(days=dt.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


@router.get("/teacher/weekly-report")
def get_weekly_progress_report(
    week_offset: int = Query(0, ge=0, le=52, description="0 = this week, 1 = last week, ..."),
    subject: Optional[str] = Query(None),
    grade: Optional[int] = Query(None, ge=1, le=12),
    chapter_id: Optional[str] = Query(None),
    class_id: Optional[str] = Query(None, max_length=36),
    staff: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    """The weekly progress report: what the class did this week, who improved, which gaps opened and closed."""
    start = _monday(utcnow()) - timedelta(weeks=week_offset)
    end = start + timedelta(days=7)
    prev_start = start - timedelta(days=7)
    scope = student_ids_in_scope(db, staff, class_id)
    only = _chapter_scope(db, chapter_id)
    activities = activity_topics(db, staff, class_id, grade, subject, only)
    reports = _scoped_reports(db, staff, subject, grade, class_id)  # newest first
    if only is not None:
        reports = [r for r in reports if _diagnoses(r, only)]

    def in_week(dt, a=start, b=end):
        return dt is not None and a <= dt < b

    def avg(values):
        values = [v for v in values if v is not None]
        return round(sum(values) / len(values), 2) if values else None

    def accuracy(rep):
        return scoped_accuracy(rep, only)

    this_week = [r for r in reports if in_week(r.created_at)]
    last_week = [r for r in reports if in_week(r.created_at, prev_start, start)]
    retake_ids = {
        rid for (rid,) in db.query(DiagnosticReportDB.id)
        .join(AssessmentAttemptDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
        .filter(AssessmentAttemptDB.is_reassessment.is_(True), DiagnosticReportDB.id.in_([r.id for r in this_week] or [""]))
    }

    names: Dict[str, str] = {}
    by_student: Dict[str, List[DiagnosticReportDB]] = {}
    for rep in reversed(reports):  # oldest first
        if rep.student_id:
            by_student.setdefault(rep.student_id, []).append(rep)

    completions = [
        c for c in db.query(ModuleCompletionDB).filter(
            ModuleCompletionDB.user_id.in_(scope), ModuleCompletionDB.status == "completed",
            activity_visible(db, staff, ModuleCompletionDB.user_id, ModuleCompletionDB.concept_id))
        if in_week(c.completed_at) and (activities is None or canonical_id(c.concept_id) in activities)
    ]
    practice = [
        p for p in db.query(PracticeAttemptDB).filter(
            PracticeAttemptDB.user_id.in_(scope),
            activity_visible(db, staff, PracticeAttemptDB.user_id, PracticeAttemptDB.concept_id),
            PracticeAttemptDB.created_at >= start, PracticeAttemptDB.created_at < end)
        if activities is None or canonical_id(p.concept_id) in activities
    ]
    interventions = [
        iv for iv in db.query(TeacherInterventionDB).filter(
            TeacherInterventionDB.student_id.in_(scope),
            activity_visible(db, staff, TeacherInterventionDB.student_id, TeacherInterventionDB.concept_id),
            _own_intervention(staff), TeacherInterventionDB.created_at >= start,
            TeacherInterventionDB.created_at < end).order_by(TeacherInterventionDB.created_at.desc())
        if activities is None or canonical_id(iv.concept_id) in activities
    ]

    opened: Dict[str, set] = {}
    closed: Dict[str, set] = {}
    students = []
    for sid, reps in by_student.items():
        mine = [r for r in reps if in_week(r.created_at)]
        done = [c for c in completions if c.user_id == sid]
        tries = [p for p in practice if p.user_id == sid]
        if not mine and not done and not tries:
            continue
        previous = [r for r in reps if r.created_at and r.created_at < start]
        before, _ = gap_state(previous, only)
        now_open, recovered = gap_state(previous + mine, only, since=start)
        for rep in mine:
            for d in _diagnoses(rep, only):
                names.setdefault(d["concept_id"], d.get("concept_name") or d["concept_id"])
        for cid in now_open - before:
            opened.setdefault(cid, set()).add(sid)
        for cid in recovered:
            closed.setdefault(cid, set()).add(sid)
        latest = mine[-1] if mine else None
        earlier = [r for r in reps if latest is not None and r.created_at and r.created_at < latest.created_at
                   and comparison_key(r) == comparison_key(latest)]
        prev_acc = accuracy(earlier[-1]) if earlier else None
        latest_acc = accuracy(latest) if latest else None
        persistent = [d["concept_id"] for d in _diagnoses(latest, only) if d.get("persistent_gap")] if latest else []
        students.append({
            "student_id": sid,
            "student_name": reps[-1].student_name or "Student",
            "diagnostics": len(mine),
            "latest_report_id": latest.id if latest else None,
            "latest_accuracy": latest_acc,
            "accuracy_change": round(latest_acc - prev_acc, 2) if latest_acc is not None and prev_acc is not None else None,
            "risk_level": (latest.risk_prediction or {}).get("overall_risk_level") if latest else None,
            "open_gaps": len(now_open),
            "persistent_gaps": [names.get(c, c) for c in persistent],
            "modules_completed": len(done),
            "practice_attempts": len(tries),
            "practice_accuracy": round(sum(1 for p in tries if p.is_correct) / len(tries), 2) if tries else None,
        })
    students.sort(key=lambda s: (not s["persistent_gaps"], RISK_ORDER.get(s["risk_level"] or "", 4), s["student_name"]))

    def top(groups: Dict[str, set]) -> List[dict]:
        rows = [{"concept_id": c, "concept_name": names.get(c, c), "student_count": len(v)} for c, v in groups.items()]
        return sorted(rows, key=lambda r: -r["student_count"])[:8]

    chapter = db.query(ChapterDB).filter_by(id=chapter_id).first() if only is not None else None
    return {
        "week_start": start.date().isoformat(),
        "week_end": (end - timedelta(days=1)).date().isoformat(),
        "subject": subject if subject and subject.lower() != "all" else None,
        "grade": grade,
        "chapter": {"id": chapter.id, "name": chapter.name} if chapter else None,
        "summary": {
            "diagnostics": len(this_week),
            "diagnostics_previous_week": len(last_week),
            "retakes": len(retake_ids),
            "students_active": len(students),
            "avg_accuracy": avg(accuracy(r) for r in this_week),
            "avg_accuracy_previous_week": avg(accuracy(r) for r in last_week),
            "students_improved": sum(1 for s in students if (s["accuracy_change"] or 0) > 0),
            "students_declined": sum(1 for s in students if (s["accuracy_change"] or 0) < 0),
            "modules_completed": len(completions),
            "practice_attempts": len(practice),
            "practice_accuracy": round(sum(1 for p in practice if p.is_correct) / len(practice), 2) if practice else None,
            "interventions_logged": len(interventions),
        },
        "new_gaps": top(opened),
        "gaps_closed": top(closed),
        "needs_attention": [s for s in students if s["persistent_gaps"] or s["risk_level"] in ("HIGH", "CRITICAL")],
        "students": students,
        "interventions": [_intervention_dict(iv, _mastery_since(db, staff, iv), names) for iv in interventions],
    }


def _own_intervention(staff):
    return TeacherInterventionDB.teacher_id == staff.id if staff.role == "TEACHER" else True


def _measurement(db, staff, student_id, concept_id, after=None):
    """Use the nearest report with enough evidence for this exact topic.
    Keep the report link even if the teacher separately recorded an outcome."""
    rows = db.query(DiagnosticReportDB.id, DiagnosticReportDB.diagnoses_matrix, DiagnosticReportDB.created_at).filter(
        DiagnosticReportDB.student_id == student_id, report_visible(db, staff))
    if after:
        rows = rows.filter(DiagnosticReportDB.created_at > after).order_by(DiagnosticReportDB.created_at)
    else:
        rows = rows.order_by(DiagnosticReportDB.created_at.desc())
    wanted = canonical_id(concept_id)
    for rid, matrix, when in rows.yield_per(25):
        for d in matrix or []:
            if (isinstance(d, dict) and canonical_id(d.get("concept_id")) == wanted
                    and d.get("status") != "insufficient_evidence" and d.get("score") is not None):
                return {"score": float(d["score"]), "report_id": rid, "date": iso(when),
                        "questions": len(d.get("supporting_question_ids") or [])}
    return None


def _mastery_since(db, staff, iv):
    return _measurement(db, staff, iv.student_id, iv.concept_id, iv.created_at) if iv.created_at else None


def _latest_mastery(db, staff, student_id, concept_id):
    return (_measurement(db, staff, student_id, concept_id) or {}).get("score")


@router.post("/teacher/interventions", status_code=201)
def create_teacher_intervention(
    payload: TeacherInterventionRequest, teacher: UserDB = Depends(require_staff), db: Session = Depends(get_db)
):
    student = db.query(UserDB).filter_by(id=payload.student_id).first()
    if not student or not in_scope(db, teacher, student.id):
        raise HTTPException(status_code=404, detail="Student not found")
    ensure_teaches_topic(db, teacher, student.id, payload.concept_id)
    if payload.report_id and not reports_for_topic(db, teacher, payload.concept_id).filter_by(
            student_id=student.id, id=payload.report_id).first():
        raise HTTPException(404, "Report not found")
    iv = TeacherInterventionDB(
        teacher_id=teacher.id,
        teacher_name=teacher.full_name,
        student_id=student.id,
        student_name=student.full_name,
        concept_id=canonical_id(payload.concept_id),
        report_id=payload.report_id,
        recommended_module_id=payload.recommended_module_id,
        observation=payload.observation,
        action_taken=payload.action_taken,
        mastery_before=payload.mastery_before if payload.mastery_before is not None else _latest_mastery(db, teacher, student.id, payload.concept_id),
        mastery_after=payload.mastery_after,
    )
    db.add(iv)
    db.commit()
    return {"status": "CREATED", "intervention_id": iv.id, "created_at": iso(iv.created_at)}


@router.patch("/teacher/interventions/{intervention_id}/outcome")
def update_intervention_outcome(
    intervention_id: str,
    mastery_after: float = Query(..., ge=0.0, le=1.0),
    action_taken: Optional[str] = Query(None),
    staff: UserDB = Depends(require_staff),
    db: Session = Depends(get_db),
):
    iv = db.query(TeacherInterventionDB).filter_by(id=intervention_id).filter(_own_intervention(staff)).first()
    if not iv or not in_scope(db, staff, iv.student_id):
        raise HTTPException(status_code=404, detail="Intervention not found")
    ensure_teaches_topic(db, staff, iv.student_id, iv.concept_id)
    iv.mastery_after = mastery_after
    if action_taken:
        iv.action_taken = action_taken
    db.commit()
    return {"status": "UPDATED", "intervention_id": iv.id, "mastery_before": iv.mastery_before,
            "mastery_after": iv.mastery_after}


@router.get("/teacher/interventions")
def list_teacher_interventions(
    student_id: Optional[str] = Query(None), staff: UserDB = Depends(require_staff), db: Session = Depends(get_db)
):
    q = db.query(TeacherInterventionDB)
    scope = student_ids_in_scope(db, staff)
    q = q.filter(TeacherInterventionDB.student_id.in_(scope),
        activity_visible(db, staff, TeacherInterventionDB.student_id, TeacherInterventionDB.concept_id),
        _own_intervention(staff))
    if student_id:
        q = q.filter_by(student_id=student_id)
    return [
        _intervention_dict(iv, _mastery_since(db, staff, iv))
        for iv in q.order_by(TeacherInterventionDB.created_at.desc()).limit(200).all()
    ]
