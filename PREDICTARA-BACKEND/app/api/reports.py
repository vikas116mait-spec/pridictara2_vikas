from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, defer, joinedload

from app.api.assessment import filter_reports_for_role
from app.api.deps import (
    activity_visible,
    class_reports,
    ensure_can_view_student,
    get_current_user,
    report_visible,
    request_language,
)
from app.core.database import get_db, iso, utcnow
from app.models.db_models import (
    AssessmentAttemptDB,
    AssessmentSessionDB,
    AttemptEvidenceDB,
    ChapterDB,
    ClassDB,
    ClassMemberDB,
    DiagnosticReportDB,
    ModuleCompletionDB,
    PracticeAttemptDB,
    UserDB,
)
from app.services.answer_check import question_problem
from app.services.cognitive import DEFAULT_SECONDS, bloom_profile, cognitive_profile, is_rushed, rushed, skill_evidence
from app.services.focus_plan import focus_plan, for_viewer
from app.services.graph import canonical_id, chapter_concepts
from app.services.learning_evidence import learning_history, report_checks
from app.services.measurement import comparison_key
from app.services.question_bank import UNSURE

router = APIRouter(tags=["reports & dashboards"])


def report_to_dict(report: DiagnosticReportDB, viewer: UserDB) -> dict:
    texts = filter_reports_for_role(
        viewer.role,
        {
            "student_report": report.student_report,
            "parent_report": report.parent_report,
            "teacher_report": report.teacher_report,
            "admin_summary": report.admin_summary,
        },
        report.moderator_status,
    )
    return {
        "id": report.id,
        "attempt_id": report.attempt_id,
        "student_id": report.student_id,
        "student_name": report.student_name,
        "grade": f"Grade {report.grade_level}" if report.grade_level else None,
        "grade_level": report.grade_level,
        "subject": report.subject,
        "created_at": iso(report.created_at),
        "dispatched_at": iso(report.dispatched_at),
        "moderator_status": report.moderator_status,
        "awaiting_review": report.moderator_status == "PENDING_REVIEW",
        "teacher_remarks": report.teacher_remarks,
        "evidence_summary": report.evidence_summary or {},
        "diagnoses_matrix": report.diagnoses_matrix or [],
        "weak_concepts": report.weak_concepts or [],
        "prerequisite_gaps": report.prerequisite_gaps or [],
        "risk_prediction": report.risk_prediction or {},
        "prescription": report.prescription or [],
        "recovery_path": report.recovery_path or [],
        "learning_impact": report.learning_impact or [],
        **texts,
    }


@router.get("/report/latest/{student_id}")
def get_latest_student_report(
    student_id: str, viewer: UserDB = Depends(get_current_user), db: Session = Depends(get_db)
):
    ensure_can_view_student(db, viewer, student_id)
    report = (
        db.query(DiagnosticReportDB).filter(report_visible(db, viewer))
        .filter_by(student_id=student_id)
        .order_by(DiagnosticReportDB.created_at.desc())
        .first()
    )
    if not report:
        raise HTTPException(status_code=404, detail="No reports for this student yet")
    return report_to_dict(report, viewer)


@router.get("/report/{report_id}")
def get_report_by_id(report_id: str, viewer: UserDB = Depends(get_current_user), db: Session = Depends(get_db),
                     language: str = Depends(request_language)):
    """A report by its id or by its attempt id."""
    report = (
        db.query(DiagnosticReportDB)
        .filter(report_visible(db, viewer))
        .filter((DiagnosticReportDB.id == report_id) | (DiagnosticReportDB.attempt_id == report_id))
        .first()
    )
    if not report or not report.student_id:
        raise HTTPException(status_code=404, detail="Report not found")
    ensure_can_view_student(db, viewer, report.student_id)
    if viewer.role == "SUPER_ADMIN":
        from app.api.platform import audit
        audit(db, viewer, "Student report opened", db.get(UserDB, report.student_id).school_id, report.id)
        db.commit()
    return _report_data(db, report, viewer, language)


@router.post("/report/{report_id}/focus-plan")
def report_focus_plan(report_id: str, cached_only: bool = False, viewer: UserDB = Depends(get_current_user),
                      db: Session = Depends(get_db), language: str = Depends(request_language)):
    """
    A teaching plan written by Gemini from this report's evidence, for teachers (and a shorter one for parents).
    cached_only=true answers only from the cache, so opening a report never spends a Gemini call by itself.
    """
    report = db.query(DiagnosticReportDB).filter(report_visible(db, viewer), DiagnosticReportDB.id == report_id).first()
    if not report or not report.student_id:
        raise HTTPException(status_code=404, detail="Report not found")
    ensure_can_view_student(db, viewer, report.student_id)
    if viewer.id == report.student_id or viewer.role == "STUDENT":
        raise HTTPException(status_code=403, detail="The teaching plan is for teachers and parents.")
    data = _report_data(db, report, viewer, language)
    if data.get("awaiting_review") and viewer.role not in ("TEACHER", "ADMIN"):
        raise HTTPException(status_code=409, detail="A teacher is still reviewing this report.")
    plan = focus_plan(data, language, generate=not cached_only)
    if plan is None:
        if cached_only:
            return {"plan": None, "available": True}
        return {"plan": None, "available": False,
                "detail": "The AI could not write a plan just now. The focus list on this page still applies."}
    return {"plan": for_viewer(plan, viewer.role), "available": True}


def _report_data(db: Session, report: DiagnosticReportDB, viewer: UserDB, language: str = "en") -> dict:
    """Everything a report page shows, for this viewer."""
    data = report_to_dict(report, viewer)
    attempt = db.query(AssessmentAttemptDB).filter_by(id=report.attempt_id).first()
    data["graded_items"] = _graded_items(db, attempt, include_reasons=viewer.role in ("ADMIN", "TEACHER"))
    if attempt and attempt.chapter_ids:
        chapters = db.query(ChapterDB).filter(ChapterDB.id.in_(attempt.chapter_ids)).order_by(ChapterDB.number)
        data["chapter_results"] = []
        for chapter in chapters:
            items = [item for item in data["graded_items"] if item["chapter_id"] == chapter.id]
            data["chapter_results"].append({
                "id": chapter.id, "name": chapter.name, "number": chapter.number,
                "total": len(items), "correct": sum(item["is_correct"] for item in items),
                "unsure": sum(item["unsure"] for item in items),
            })
    data["cognitive_profile"] = cognitive_profile(data["graded_items"], _score_history(db, report))
    if report.creative_task:
        data["creative_task"] = {k: v for k, v in report.creative_task.items() if k not in ("assigned_by", "reviewer")}
        if "score" in report.creative_task:
            data["cognitive_profile"].setdefault("bloom", []).append(
                {"key": "create", "right": report.creative_task["score"], "total": 3})
    if report.reasoning and (viewer.role != "PARENT" or not data["awaiting_review"]):
        data["reasoning"] = {k: v for k, v in report.reasoning.items() if k != "reviewer"}
    _skill_breakdown(db, report, data)
    data["learning_history"] = learning_history(db, report, viewer)
    data["retention"] = report_checks(db, report, viewer)
    _annotate_evidence(db, report, data)
    if viewer.id != report.student_id:
        # Class averages are for teachers and parents; the student's own page stays about their own work.
        data["class_comparison"] = class_comparison(db, report, viewer)
    data["coverage"] = _coverage(db, attempt, data["diagnoses_matrix"])
    data["retake"] = _retake_target(attempt)
    data["is_reassessment"] = bool(attempt and attempt.is_reassessment)
    data["assessment_id"] = attempt.assessment_id if attempt else None
    data["chapter_id"] = attempt.selected_chapter_id if attempt else None
    # What the student said they find hard: for the student, their parents and their teachers.
    data["learning_difficulty_note"] = attempt.learning_difficulty_note if attempt else None
    if viewer.id != report.student_id:
        # The follow-ups started from this report: what happened after the finding (staff and parents).
        from app.api.followups import followups_for_report
        data["followups"] = followups_for_report(db, report, viewer, language)
    return data


def _annotate_evidence(db, report, data):
    """Count distinct, unassisted items across recent attempts. Never mutate a stored report."""
    doubtful = data["cognitive_profile"].get("session_quality", {}).get("doubtful", False)
    graded = {item["question_id"]: item for item in data["graded_items"]}
    flagged = {qid for qid, item in graded.items() if item.get("validation_issue")}
    if doubtful or flagged:
        data["risk_prediction"] = {**data["risk_prediction"], "needs_recheck": True,
                                   "longitudinal_trajectory_note": "Check these topics again before interpreting risk."}
    prior = (db.query(DiagnosticReportDB.diagnoses_matrix, DiagnosticReportDB.evidence_summary)
             .filter(DiagnosticReportDB.student_id == report.student_id, DiagnosticReportDB.subject == report.subject,
                     DiagnosticReportDB.grade_level == report.grade_level, DiagnosticReportDB.created_at < report.created_at)
             .order_by(DiagnosticReportDB.created_at.desc()).limit(10).all())
    seen, sessions = {}, {}
    for matrix, summary in prior:
        if ((summary or {}).get("session_quality") or {}).get("doubtful"):
            continue
        for d in matrix or []:
            if not isinstance(d, dict) or not d.get("independent_question_ids"):
                continue
            cid = canonical_id(d["concept_id"])
            seen.setdefault(cid, set()).update(d["independent_question_ids"])
            sessions[cid] = sessions.get(cid, 0) + 1
    out = []
    for d in data["diagnoses_matrix"]:
        cid = canonical_id(d["concept_id"])
        refs = set(d.get("supporting_question_ids") or [])
        if "independent_question_ids" in d:
            current = set(d["independent_question_ids"] or [])
        else:
            # Before score v2, the session snapshot is the only record of benchmark, hints and time.
            current = {qid for qid in refs if (item := graded.get(qid))
                       and (item.get("benchmark_seconds") or item.get("difficulty") in DEFAULT_SECONDS)
                       and (item.get("time_spent_seconds") or 0) > 0
                       and not (item.get("unsure") or item.get("hint_used") or rushed(item))}
        current -= flagged
        distinct = len(seen.get(cid, set()) | current)
        attempts = sessions.get(cid, 0) + int(bool(current))
        level = "limited"
        if not (doubtful or refs & flagged) and len(current) >= 2 and d.get("status") != "insufficient_evidence":
            if distinct >= 8 and attempts >= 2:
                level = "higher"
            elif distinct >= 5:
                level = "moderate"
            elif distinct >= 3:
                level = "preliminary"
        view = {**d, "evidence_count": distinct, "evidence_sessions": attempts, "evidence_level": level}
        if refs & flagged:
            view["reason"] = "Ask a teacher to check the question before interpreting this topic score."
        elif "independent_question_ids" not in d and level == "limited":
            view["reason"] = "This earlier result has limited evidence. Try a fresh question without hints."
        out.append(view)
    data["diagnoses_matrix"] = out


def _coverage(db: Session, attempt, matrix: list) -> dict | None:
    """Which of the chapter's topics this test covered: a 20-question test covers about eight."""
    if not attempt or not attempt.selected_chapter_id or attempt.diagnostic_mode == "concept":
        return None
    recs = chapter_concepts(db, attempt.selected_chapter_id)
    if not recs:
        return None
    tested = {canonical_id(d.get("concept_id")) for d in matrix or [] if isinstance(d, dict)}
    untested = [{"concept_id": r.id, "concept_name": r.name} for r in recs if r.id not in tested]
    return {"chapter_topics": len(recs), "tested": len(recs) - len(untested), "untested": untested}


def _retake_target(attempt) -> dict | None:
    """What to test again to measure improvement against this report."""
    if not attempt:
        return None
    if attempt.selected_concept_id and (attempt.diagnostic_mode == "concept" or not attempt.selected_chapter_id):
        return {"mode": "concept", "concept_id": attempt.selected_concept_id, "chapter_id": None}
    if attempt.selected_chapter_id:
        return {"mode": "chapter", "chapter_id": attempt.selected_chapter_id, "concept_id": None}
    return None


def _graded_items(db: Session, attempt, *, include_reasons=False) -> list:
    """The answer review for a finished test: what was asked, what was chosen and what was right."""
    if not attempt:
        return []
    questions, order, selections = {}, [], {}
    if attempt.session_id:
        row = db.query(AssessmentSessionDB.questions, AssessmentSessionDB.state).filter_by(id=attempt.session_id).first()
        if row:
            if include_reasons:
                selections = (row[1] or {}).get("selections", {})
            questions = {q.get("id"): q for q in (row[0] or [])}
            # Adaptive tests: the order the questions were answered in; otherwise the order they were shown.
            order = [a.get("question_id") for a in ((row[1] or {}).get("answers") or [])] or list(questions)
    rank = {qid: i for i, qid in enumerate(order)}
    # The answer review never shows the photos of rough work, which can be megabytes each: leave them out.
    evidence = (
        db.query(AttemptEvidenceDB)
        .options(defer(AttemptEvidenceDB.rough_work_image_base64), defer(AttemptEvidenceDB.ocr_raw_transcription))
        .filter_by(attempt_id=attempt.id)
        .all()
    )
    evidence.sort(key=lambda e: rank.get(e.question_id, len(rank)))
    first_choices, help_used, hint_ids = {}, {}, set()
    if attempt.report is not None:
        first_choices = (attempt.report.evidence_summary or {}).get("first_choices") or {}
        help_used = (attempt.report.evidence_summary or {}).get("help") or {}
        hint_ids = set((attempt.report.evidence_summary or {}).get("hint_ids") or [])
    items = []
    for ev in evidence:
        q = questions.get(ev.question_id) or {}
        options = q.get("options") or []
        unsure = ev.selected_option_id == UNSURE
        chosen = {"text": "I'm not sure"} if unsure else next(
            (o for o in options if o.get("id") == ev.selected_option_id), {})
        right = next((o for o in options if o.get("is_correct")), {})
        first = next((o for o in options if o.get("id") == first_choices.get(ev.question_id)), None)
        items.append({
            "question_id": ev.question_id,
            "chapter_id": q.get("chapter_id"),
            "concept_id": ev.concept_id,
            "concept_name": q.get("concept_name"),
            "selected_option_id": ev.selected_option_id,
            "correct_option_id": right.get("id"),
            "is_correct": bool(ev.is_correct),
            "rationale": chosen.get("rationale"),
            "prompt": q.get("prompt"),
            "validation_issue": question_problem(q.get("prompt") or "", [o.get("text") or "" for o in options],
                                                  [i for i, o in enumerate(options) if o.get("is_correct")]) if options else None,
            "selected_text": chosen.get("text"),
            "correct_text": right.get("text"),
            # First attempt, kept apart from the final answer (only present when the student changed it).
            "first_selected_option_id": first.get("id") if first else None,
            "first_selected_text": first.get("text") if first else None,
            "first_attempt_correct": bool(first.get("is_correct")) if first else bool(ev.is_correct),
            "time_spent_seconds": ev.time_spent_seconds,
            "answer_changes": ev.answer_changes or 0,
            "difficulty": q.get("difficulty"),
            "bloom_level": q.get("bloom_level"),
            "bloom_source": q.get("bloom_source"),
            "attempts": 1 + (ev.answer_changes or 0),
            **({"selection": selections[ev.question_id]} if ev.question_id in selections else {}),
            "category": q.get("category"),
            "benchmark_seconds": q.get("benchmark_seconds"),
            # A wrong answer too fast to have read the question is a possible guess, whatever option it was.
            "mistake_type": None if ev.is_correct else (
                "IMPULSIVE_GUESS" if not unsure and is_rushed(ev.time_spent_seconds, q.get("benchmark_seconds")
                                                              or DEFAULT_SECONDS.get(q.get("difficulty") or "", 110))
                else chosen.get("error_category")),
            "unsure": unsure,
            "hint_used": ev.question_id in hint_ids or help_used.get(ev.question_id) == "hint",
        })
    return items


HISTORY_POINTS = 8
MIN_PEERS = 3  # fewer classmates than this and an "average" could reveal one child's result
PEER_REPORT_SCAN = 2000


def class_comparison(db: Session, report: DiagnosticReportDB, viewer=None) -> dict | None:
    """
    Match the scope of the assessment and the current roster. Without a roster,
    label the wider same-school grade benchmark explicitly. Never pool ambiguous classes.
    """
    student = db.query(UserDB.school_id, UserDB.grade_level).filter(UserDB.id == report.student_id).first()
    if not student:
        return None
    school_id, grade = student
    grade = report.grade_level or grade
    peers = db.query(UserDB.id).filter(
        UserDB.role == "STUDENT", UserDB.id != report.student_id,
        UserDB.school_id == school_id if school_id else UserDB.school_id.is_(None),
    )
    matches = db.query(ClassDB).join(ClassMemberDB).filter(
        ClassMemberDB.student_id == report.student_id, ClassDB.school_id == school_id,
        ClassDB.grade_level == grade, ClassDB.subject == report.subject)
    if viewer is not None and viewer.role == "TEACHER":
        matches = matches.filter(ClassDB.teacher_id == viewer.id)
    matches = matches.limit(2).all()
    if len(matches) > 1 or not grade:
        return None
    if matches:
        peers = peers.filter(UserDB.id.in_(db.query(ClassMemberDB.student_id).filter_by(class_id=matches[0].id)))
        context = {"scope": "class", "label": matches[0].name}
    elif viewer is not None and viewer.role == "TEACHER":
        return None
    else:
        peers = peers.filter(UserDB.grade_level == grade)
        context = {"scope": "grade", "label": f"School · Grade {grade} · {report.subject}"}
    attempt = report.attempt
    if not attempt:
        return None
    rows = (
        db.query(DiagnosticReportDB.student_id, DiagnosticReportDB.evidence_summary,
                 DiagnosticReportDB.diagnoses_matrix, AssessmentAttemptDB.chapter_ids)
        .join(AssessmentAttemptDB, AssessmentAttemptDB.id == DiagnosticReportDB.attempt_id)
        .filter(DiagnosticReportDB.student_id.in_(peers),
                AssessmentAttemptDB.selected_chapter_id == attempt.selected_chapter_id,
                AssessmentAttemptDB.selected_concept_id == attempt.selected_concept_id,
                DiagnosticReportDB.grade_level == grade,
                DiagnosticReportDB.subject == report.subject if report.subject is not None
                else DiagnosticReportDB.subject.is_(None),
                DiagnosticReportDB.created_at <= report.created_at)
        .order_by(DiagnosticReportDB.created_at.desc())
        .limit(PEER_REPORT_SCAN)
        .all()
    )
    latest = {}
    for sid, summary, matrix, chapters in rows:
        if set(chapters or []) != set(attempt.chapter_ids or []):
            continue
        latest.setdefault(sid, (summary or {}, matrix or []))
    scores = [s.get("accuracy") for s, _ in latest.values() if s.get("accuracy") is not None]
    if len(scores) < MIN_PEERS:
        return {**context, "peers": len(scores), "enough": False}
    mine = (report.evidence_summary or {}).get("accuracy")
    by_concept = {}
    for _, matrix in latest.values():
        for d in matrix:
            if isinstance(d, dict) and d.get("concept_id") and d.get("score") is not None:
                by_concept.setdefault(canonical_id(d["concept_id"]), []).append(float(d.get("accuracy", d["score"])))
    return {
        **context, "peers": len(scores),
        "enough": True,
        "average": round(sum(scores) / len(scores), 3),
        # Share of classmates this score is above (ties count half), as a whole percentage.
        "above_share": None if mine is None else round(
            (sum(1 for x in scores if x < mine) + 0.5 * sum(1 for x in scores if x == mine)) / len(scores) * 100),
        "concepts": {cid: round(sum(v) / len(v), 3) for cid, v in by_concept.items() if len(v) >= MIN_PEERS},
    }


def _skill_breakdown(db, report, data):
    profile = data["cognitive_profile"]
    items = data["graded_items"]
    task = report.creative_task or {}
    summary = report.evidence_summary or {}
    if task:
        profile["written_status"] = "marked" if "score" in task else "submitted" if "answer" in task else "open"
    if summary.get("bloom_targets"):
        # The score ring, comparisons and historical accuracy retain the original MCQ denominator.
        combined = None
        if "score" in task:
            combined = round((summary["correct_answers"] + task["score"] / 3) * 5, 2)
        profile["comprehensive"] = {"targets": summary["bloom_targets"], "percent": combined}
    groups = {}
    for item in items:
        if item.get("chapter_id"):
            groups.setdefault(item["chapter_id"], []).append(item)
    chapters = []
    if groups:
        labels = db.query(ChapterDB.id, ChapterDB.name).filter(ChapterDB.id.in_(groups)).order_by(ChapterDB.number)
        for cid, name in labels:
            group = groups[cid]
            levels = bloom_profile(group)
            associated = task.get("chapter_id") == cid
            if associated and "score" in task:
                levels.append({"key": "create", "right": task["score"], "total": 3})
            chapters.append({"id": cid, "name": name, "bloom": levels,
                             "written_status": profile.get("written_status") if associated else None,
                             "evidence": skill_evidence(group, profile.get("session_quality", {}).get("doubtful"))})
    profile["bloom_chapters"] = chapters
    if not report.student_id:
        return
    r = DiagnosticReportDB
    recent = db.query(r.evidence_summary, r.creative_task).filter(
        r.student_id == report.student_id, r.grade_level == report.grade_level,
        r.subject == report.subject, r.created_at <= report.created_at,
    ).order_by(r.created_at.desc(), r.id.desc()).limit(HISTORY_POINTS).all()
    totals = {}
    for ev, work in recent:
        for row in _skill_points(ev, work):
            entry = totals.setdefault(row["key"], {"key": row["key"], "right": 0, "total": 0})
            entry["right"] += row["right"]
            entry["total"] += row["total"]
    profile["bloom_subject"] = {"name": report.subject, "tests": len(recent), "bloom": list(totals.values())}


def _skill_points(summary, task):
    rows = list((summary or {}).get("bloom") or [])
    if task and "score" in task:
        rows.append({"key": "create", "right": task["score"], "total": 3})
    return rows


def _score_history(db: Session, report: DiagnosticReportDB) -> list:
    """Only previous tests on the same grade, subject and selection, oldest first."""
    if not report.student_id:
        return []
    key = comparison_key(report)
    rows = (db.query(DiagnosticReportDB).options(joinedload(DiagnosticReportDB.attempt))
            .filter(DiagnosticReportDB.student_id == report.student_id, DiagnosticReportDB.subject == report.subject,
                    DiagnosticReportDB.grade_level == report.grade_level, DiagnosticReportDB.created_at <= report.created_at)
            .order_by(DiagnosticReportDB.created_at.desc(), DiagnosticReportDB.id.desc()).yield_per(25))
    history = []
    for row in rows:
        if comparison_key(row) == key:
            history.append({"report_id": row.id, "date": iso(row.created_at),
                            "bloom": _skill_points(row.evidence_summary, row.creative_task),
                            "accuracy": (row.evidence_summary or {}).get("accuracy"), "is_current": row.id == report.id})
            if len(history) >= HISTORY_POINTS:
                break
    return list(reversed(history))


@router.get("/user/{user_id}/history")
def get_user_history(user_id: str, viewer: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    ensure_can_view_student(db, viewer, user_id)
    # Each attempt with the few report fields shown, in one query (not one more query per attempt).
    rows = (
        db.query(AssessmentAttemptDB, DiagnosticReportDB.id, DiagnosticReportDB.weak_concepts,
                 DiagnosticReportDB.prerequisite_gaps, DiagnosticReportDB.moderator_status)
        .outerjoin(DiagnosticReportDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
        .filter(AssessmentAttemptDB.user_id == user_id, report_visible(db, viewer))
        .order_by(AssessmentAttemptDB.started_at.desc())
        .all()
    )
    return {
        "user_id": user_id,
        "attempts": [
            {
                "attempt_id": att.id,
                "report_id": report_id,
                "status": att.status,
                "started_at": iso(att.started_at),
                "is_reassessment": bool(att.is_reassessment),
                "total_time_spent_seconds": att.total_time_spent_seconds,
                "weak_concepts": (weak or []) if report_id else [],
                "prerequisite_gaps": (gaps or []) if report_id else [],
                "moderator_status": status if report_id else None,
            }
            for att, report_id, weak, gaps, status in rows
        ],
    }


@router.get("/student/dashboard/{user_id}")
def get_student_dashboard(user_id: str, viewer: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Progress, mastery, gaps, module completion, practice accuracy and next recommended activity."""
    ensure_can_view_student(db, viewer, user_id)
    if viewer.role == "SUPER_ADMIN":
        from app.api.platform import audit
        target = db.get(UserDB, user_id)
        if not target or target.role != "STUDENT":
            raise HTTPException(404, "Student not found")
        audit(db, viewer, "Student dashboard opened", target.school_id, target.id)
        db.commit()
    rows = (
        db.query(AssessmentAttemptDB, DiagnosticReportDB.id)
        .outerjoin(DiagnosticReportDB, DiagnosticReportDB.attempt_id == AssessmentAttemptDB.id)
        .filter(AssessmentAttemptDB.user_id == user_id, report_visible(db, viewer))
        .order_by(AssessmentAttemptDB.completed_at.desc())
        .all()
    )
    attempts = [a for a, _ in rows]
    report_of = {a.id: report_id for a, report_id in rows}
    latest_report = (
        db.query(DiagnosticReportDB)
        .filter_by(student_id=user_id).filter(report_visible(db, viewer))
        .order_by(DiagnosticReportDB.created_at.desc())
        .first()
    )
    completions = db.query(ModuleCompletionDB).filter_by(user_id=user_id).filter(
        activity_visible(db, viewer, ModuleCompletionDB.user_id, ModuleCompletionDB.concept_id)).all()
    practice = db.query(PracticeAttemptDB).filter_by(user_id=user_id).filter(
        activity_visible(db, viewer, PracticeAttemptDB.user_id, PracticeAttemptDB.concept_id)).all()

    completed_mods = [f"mod_{canonical_id(c.concept_id)}" for c in completions if c.status == "completed"]
    pending_mods = [f"mod_{canonical_id(c.concept_id)}" for c in completions if c.status != "completed"]
    first = [p for p in practice if p.is_first_attempt]
    later = [p for p in practice if not p.is_first_attempt]

    def accuracy(items):
        return round(sum(1 for p in items if p.is_correct) / len(items), 2) if items else None

    module_status = {canonical_id(c.concept_id): (c.status, c.progress_percent or 0) for c in completions}
    reassessments = [a for a in attempts if a.is_reassessment]
    next_activity = "Take a skill check on a chapter or topic"
    next_action = {"type": "diagnostic"}
    if latest_report:
        gaps = list(dict.fromkeys(
            canonical_id(g) for g in (latest_report.prerequisite_gaps or []) + (latest_report.weak_concepts or [])))
        completed_concepts = {canonical_id(c.concept_id) for c in completions if c.status == "completed"}
        remaining = [g for g in gaps if g not in completed_concepts]
        if remaining:
            names = {
                canonical_id(d.get("concept_id")): d.get("concept_name")
                for d in (latest_report.diagnoses_matrix or [])
                if isinstance(d, dict)
            }
            next_activity = f"Practise {names.get(remaining[0]) or remaining[0]}"
            next_action = {"type": "practice", "concept_id": remaining[0]}
        elif gaps and not (attempts and attempts[0].is_reassessment):
            next_activity = "Take the skill check again to see how much you have improved"
            latest_attempt = db.get(AssessmentAttemptDB, latest_report.attempt_id)
            target = _retake_target(latest_attempt)
            if target:
                next_action = {"type": "reassess", **target}
        else:
            next_activity = "Move on to the next chapter"

    student = db.get(UserDB, user_id)  # usually the viewer, already loaded
    return {
        "user_id": user_id,
        "student_name": student.full_name if student else None,
        "grade_level": student.grade_level if student else None,
        "total_assessments": len(attempts),
        "diagnostic_count": len(attempts) - len(reassessments),
        "reassessment_count": len(reassessments),
        "concept_mastery": latest_report.diagnoses_matrix if latest_report else [],
        "weak_concepts": [canonical_id(c) for c in latest_report.weak_concepts or []] if latest_report else [],
        "prerequisite_gaps": [canonical_id(c) for c in latest_report.prerequisite_gaps or []] if latest_report else [],
        # The recovery path of the latest report: the modules recommended now, prerequisites first.
        "recommended_modules": [
            {
                "module_id": f"mod_{canonical_id(p['concept_id'])}",
                "concept_id": canonical_id(p["concept_id"]),
                "concept_name": p.get("concept_name"),
                "is_prerequisite": bool(p.get("is_prerequisite_gap")),
                "is_additional": bool(p.get("is_additional")),
                "reason": p.get("reason"),
                "status": module_status.get(canonical_id(p["concept_id"]), ("pending", 0))[0],
                "progress_percent": module_status.get(canonical_id(p["concept_id"]), ("pending", 0))[1],
            }
            for p in (latest_report.prescription or [])
            if isinstance(p, dict) and p.get("concept_id")
        ] if latest_report else [],
        "persistent_gaps": [
            canonical_id(d["concept_id"]) for d in (latest_report.diagnoses_matrix or [])
            if isinstance(d, dict) and d.get("persistent_gap")
        ] if latest_report else [],
        "completed_modules": completed_mods,
        "pending_modules": pending_mods,
        "practice_stats": {
            "total_practice_attempts": len(practice),
            "first_attempt_count": len(first),
            "first_attempt_accuracy": accuracy(first),
            "subsequent_attempt_count": len(later),
            "subsequent_attempt_accuracy": accuracy(later),
            # Right answers by the help they needed: the change from "with help" to "on their own" is the learning.
            "right_on_own": sum(1 for p in practice if p.is_correct and (p.help_level or "on_own") == "on_own"),
            "right_after_hint": sum(1 for p in practice if p.is_correct and p.help_level == "after_hint"),
            "right_after_solution": sum(1 for p in practice if p.is_correct and p.help_level == "after_solution"),
        },
        "next_recommended_activity": next_activity,
        "next_action": next_action,
        "assessment_history": [
            {
                "id": a.id,
                "report_id": report_of.get(a.id),
                "chapter_id": a.selected_chapter_id,
                "assessment_id": a.assessment_id,
                "mode": a.diagnostic_mode or "chapter",
                "is_reassessment": bool(a.is_reassessment),
                "completed_at": iso(a.completed_at),
                "time_spent_seconds": a.total_time_spent_seconds,
            }
            for a in attempts[:10]
        ],
    }


@router.get("/create-tasks")
def pending_creative_work(viewer=Depends(get_current_user), db: Session = Depends(get_db)):
    if viewer.role == "STUDENT":
        reports = db.query(DiagnosticReportDB).filter_by(student_id=viewer.id)
    elif viewer.role in ("ADMIN", "TEACHER"):
        reports = class_reports(db, viewer, None)
    else:
        raise HTTPException(403, "Student or school staff access required")
    r = DiagnosticReportDB
    pending = reports.filter(r.creative_task.isnot(None) | r.reasoning.isnot(None)).with_entities(
        r.id, r.student_name, r.subject, r.creative_task, r.reasoning).order_by(r.created_at.desc())
    work = []
    for row in pending:
        task = row.creative_task or {}
        staff = viewer.role != "STUDENT"
        explain = staff and row.reasoning and "review" not in row.reasoning
        if explain or (task and "score" not in task and ("answer" in task) == staff):
            work.append({"id": row.id, "subject": row.subject, "student": row.student_name,
                         "section": "reasoning" if explain else "create"})
    return work


class CreateTaskAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=3, max_length=3000)
    score: int | None = Field(None, ge=0, le=3, strict=True)


@router.post("/report/{report_id}/create-task/{action}")
def creative_work(report_id: str, action: str, body: CreateTaskAction,
                  viewer: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """One written task per diagnostic, marked by an assigned teacher independently of test accuracy."""
    report = db.query(DiagnosticReportDB).filter(
        DiagnosticReportDB.id == report_id, report_visible(db, viewer)).with_for_update().first()
    if not report or not report.student_id:
        raise HTTPException(404, "Report not found")
    ensure_can_view_student(db, viewer, report.student_id)
    task = report.creative_task or {}
    now = iso(utcnow())
    if action == "submit":
        if viewer.role != "STUDENT" or viewer.id != report.student_id or body.score is not None:
            raise HTTPException(403, "Only the assigned student can submit an answer")
        if not task or "answer" in task:
            raise HTTPException(409, "No open task on this report.")
        task = {**task, "answer": body.text, "submitted_at": now}
    elif viewer.role not in ("TEACHER", "ADMIN") or viewer.id == report.student_id:
        raise HTTPException(403, "Only school staff can assign or review student work")
    elif action == "assign":
        if task or body.score is not None:
            raise HTTPException(409, "Only one task can be assigned per report.")
        task = {"prompt": body.text, "assigned_at": now, "assigned_by": viewer.id}
    elif action == "review":
        if "answer" not in task or "score" in task or body.score is None:
            raise HTTPException(409, "A submitted answer and a new score are required.")
        task = {**task, "feedback": body.text, "score": body.score, "reviewed_at": now, "reviewer": viewer.id}
    else:
        raise HTTPException(404, "Unknown task action")
    report.creative_task = task
    db.commit()
    return {"saved": True}
