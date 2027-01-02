"""Fresh delayed checks. Only the original diagnostic schedules work, never a follow-up."""
from collections import Counter, defaultdict
from datetime import timedelta
from secrets import SystemRandom

from fastapi import HTTPException

from app.core.database import iso, utcnow
from app.models.db_models import (
    AssessmentSessionDB,
    AttemptEvidenceDB,
    CurriculumRecordDB,
    DiagnosticReportDB,
    RetentionCheckDB,
)
from app.models.schemas import Question
from app.services.cognitive import is_rushed
from app.services.question_bank import UNSURE, bank_questions, to_public
from app.services.question_quality import exposures, normalized, unseen
from app.services.sessions import is_live

DAYS = (7, 15, 30)


def check_view(check, now):
    day = check.day
    later = next((d for d in DAYS if d > day), None)
    status = ("completed" if check.result_id else "upcoming" if now < check.due_at else
              "missed" if later and now >= check.due_at + timedelta(days=later - day) else "due")
    return {"id": check.id, "source_id": check.source_id, "day": day, "due_at": iso(check.due_at),
            "status": status, "result_id": check.result_id, "comparison": check.comparison}


def _source_questions(db, report):
    attempt = report.attempt
    session = db.get(AssessmentSessionDB, attempt.session_id)
    if not session or session.user_id != report.student_id:
        raise HTTPException(409, "The original questions are unavailable.")
    answers = db.query(AttemptEvidenceDB.question_id, AttemptEvidenceDB.is_correct,
                       AttemptEvidenceDB.selected_option_id, AttemptEvidenceDB.time_spent_seconds).filter_by(
                           attempt_id=report.attempt_id)
    by_id = {a.question_id: a for a in answers}
    summary = report.evidence_summary or {}
    hints = set(summary.get("hint_ids") or [])
    hints.update(k for k, v in (summary.get("help") or {}).items() if v == "hint")
    doubtful = (summary.get("session_quality") or {}).get("doubtful")
    baseline = defaultdict(list)
    for q in session.questions:
        a = by_id.get(q["id"])
        if not a:
            continue
        independent = (not doubtful and a.selected_option_id != UNSURE and q["id"] not in hints
                       and (a.time_spent_seconds or 0) > 0
                       and not is_rushed(a.time_spent_seconds, q.get("benchmark_seconds")))
        baseline[q["concept_id"]].append((q, bool(a.is_correct) if independent else None))
    return baseline


def _pick(db, report):
    baseline = _source_questions(db, report)
    allowed = [cid for (cid,) in db.query(CurriculumRecordDB.id).filter(
        CurriculumRecordDB.record_type == "concept", CurriculumRecordDB.id.in_(baseline),
        CurriculumRecordDB.subject == report.subject, CurriculumRecordDB.class_level == report.grade_level)]
    seen = exposures(db, report.student_id, {"grade": report.grade_level, "subject": report.subject})
    pool = [q for q in bank_questions(db, allowed, verified_only=True) if unseen(q, seen)]
    rng = SystemRandom()
    rng.shuffle(pool)
    chosen, comparisons, used = [], {}, Counter()
    while pool and len(chosen) < 5:
        def rank(q):
            same = any(source.get("bloom_level") == q.bloom_level and source.get("difficulty") == q.difficulty
                       for source, _ in baseline[q.concept_id])
            return (used[q.concept_id], q.concept_id not in (report.weak_concepts or []), not same)
        q = min(pool, key=rank)
        used[q.concept_id] += 1
        chosen.append(q)
        matches = [right for original, right in baseline[q.concept_id] if right is not None
                   and original.get("bloom_level") == q.bloom_level and original.get("difficulty") == q.difficulty]
        if matches:
            comparisons[q.id] = sum(matches) / len(matches)
        pool = [other for other in pool if normalized(other.prompt) != normalized(q.prompt)]
    if not chosen:
        raise HTTPException(409, "No unused approved questions remain for these topics. Ask your teacher to add more.")
    return chosen, comparisons


def start_check(db, user, check_id):
    check = db.query(RetentionCheckDB).join(DiagnosticReportDB, DiagnosticReportDB.id == RetentionCheckDB.source_id).filter(
        RetentionCheckDB.id == check_id, DiagnosticReportDB.student_id == user.id
    ).with_for_update().first()
    if not check:
        raise HTTPException(404, "Check not found")
    if check_view(check, utcnow())["status"] != "due":
        raise HTTPException(409, "This check is not due or has already been completed.")
    report = db.get(DiagnosticReportDB, check.source_id)
    session = db.get(AssessmentSessionDB, check.session_id) if check.session_id else None
    if session and session.status in ("submitting", "submitted"):
        raise HTTPException(409, "This check is being processed.")
    if session and is_live(session):
        questions = [Question(**q) for q in session.questions]
    else:
        questions, baseline = _pick(db, report)
        session = AssessmentSessionDB(
            user_id=user.id, kind="retention", mode="retention", grade_level=report.grade_level,
            subject=report.subject, questions=[q.model_dump(mode="json") for q in questions],
            state={"retention_id": check.id, "baseline": baseline})
        db.add(session)
        db.flush()
        check.session_id = session.id
        db.commit()
    return {"session_id": session.id, "questions": [to_public(q, diagnostic=True) for q in questions],
            "subject": report.subject, "grade": report.grade_level, "retention_day": check.day}


def finish_check(db, report, session, graded, user, now):
    if user.role != "STUDENT":
        return
    if session.kind != "retention":
        if session.kind in ("diagnostic", "adaptive") and not report.attempt.is_reassessment and session.mode in (
                "chapter", "concept", "chapters", "subject"):
            for day in DAYS:
                db.add(RetentionCheckDB(source_id=report.id, day=day, due_at=now + timedelta(days=day)))
        return
    check = db.query(RetentionCheckDB).filter_by(id=session.state["retention_id"],
        session_id=session.id, result_id=None).with_for_update().one()
    source = db.get(DiagnosticReportDB, check.source_id)
    baseline = session.state["baseline"]
    doubtful = ((report.evidence_summary or {}).get("session_quality") or {}).get("doubtful")
    pairs = [g for g in graded if not doubtful and g.question.id in baseline and not g.hint_used and not g.unsure
             and (g.time_spent_seconds or 0) > 0 and not is_rushed(g.time_spent_seconds, g.question.benchmark_seconds)]
    check.result_id = report.id
    check.comparison = {
        "elapsed_days": (now - source.created_at).days, "matched": len(pairs),
        "before": round(100 * sum(baseline[g.question.id] for g in pairs) / len(pairs)) if pairs else None,
        "after": round(100 * sum(g.is_correct for g in pairs) / len(pairs)) if pairs else None,
    }
