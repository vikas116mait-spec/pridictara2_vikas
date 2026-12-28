"""
Follow-ups on report findings: the loop after a report says, for example, that a student mixes up perimeter and area.

Staff assign a follow-up to one or more students. The student does a short check (two questions), a lesson with a
worked example and guided questions (skipped when the check shows no mix-up), one question alone with a reason,
a short reflection, and a week later one new question without hints. Answers are marked on the server; the rubric
fills itself in from the options chosen, and the teacher records whether the check confirmed the finding.

Students see and answer only their own follow-ups. Parents see a summary for their children. Teachers manage their own follow-ups for enrolled students.
"""

from datetime import datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import (
    STAFF_ROLES,
    activity_visible,
    class_reports,
    class_topics,
    ensure_can_view_student,
    ensure_teaches_topic,
    get_current_user,
    reports_for_topic,
    request_language,
    require_staff,
    student_ids_in_scope,
)
from app.core.database import get_db, iso, utcnow
from app.models.db_models import DiagnosticReportDB, FollowupDB, UserDB
from app.services import activities as act
from app.services.graph import canonical_id

router = APIRouter(prefix="/followups", tags=["followups"])

MAX_BULK = 60
QUEUE_REPORT_SCAN = 1000
FINISHED_SHOWN = 20
OPEN_STAGES = ("verify", "teach", "apply", "reflect", "recheck")
NEEDS_CHECK = ("weak", "developing")


class FollowupCreate(BaseModel):
    student_ids: List[str] = Field(min_length=1, max_length=MAX_BULK)
    activity_id: str = Field(min_length=1, max_length=60)
    concept_id: Optional[str] = Field(default=None, max_length=100)
    report_id: Optional[str] = Field(default=None, max_length=36)


class FollowupAnswer(BaseModel):
    item_id: str = Field(min_length=1, max_length=20)
    option_id: Optional[str] = Field(default=None, max_length=20)
    text: Optional[str] = Field(default=None, max_length=2000)
    explanation: Optional[str] = Field(default=None, max_length=2000)
    used_hint: bool = False


class FollowupReview(BaseModel):
    verdict: Optional[str] = Field(default=None, max_length=20)
    note: Optional[str] = Field(default=None, max_length=1000)
    rubric: Optional[Dict[str, bool]] = None
    close: bool = False


# ---------------------------------------------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------------------------------------------
def _state(f: FollowupDB) -> dict:
    return {"stage": f.stage, "answers": f.answers or {}, "recheck_item_id": f.recheck_item_id,
            "recheck_due_at": f.recheck_due_at, "recheck_early": bool(f.recheck_early),
            "teach_skipped": bool(f.teach_skipped)}


def _activity(f: FollowupDB) -> dict:
    activity = act.get(f.activity_id)
    if activity is None:
        raise HTTPException(status_code=410, detail="This activity is no longer available")
    return activity


def _visible_followups(db, viewer):
    q = db.query(FollowupDB)
    if viewer.role == "TEACHER":
        reports = class_reports(db, viewer, None).with_entities(DiagnosticReportDB.id)
        q = q.filter(FollowupDB.teacher_id == viewer.id,
                     FollowupDB.student_id.in_(student_ids_in_scope(db, viewer)),
                     FollowupDB.report_id.is_(None) | FollowupDB.report_id.in_(reports),
                     FollowupDB.concept_id.is_(None) | activity_visible(
                         db, viewer, FollowupDB.student_id, FollowupDB.concept_id))
    return q


def _load(db: Session, user: UserDB, followup_id: str) -> FollowupDB:
    f = _visible_followups(db, user).filter_by(id=followup_id).first()
    if f is None:
        raise HTTPException(status_code=404, detail="Not found")
    ensure_can_view_student(db, user, f.student_id)
    return f


def _brief(f: FollowupDB, activity: Optional[dict], lang: str, now: datetime, staff: bool,
           names: Optional[Dict[str, str]] = None) -> dict:
    """One follow-up in a list: who, what, where it stands and what it has shown."""
    state = _state(f)
    out = {
        "id": f.id,
        "student_id": f.student_id,
        "student_name": (names or {}).get(f.student_id),
        "activity_id": f.activity_id,
        "title": act.tr(activity["title"], lang) if activity else f.activity_id,
        "concept_id": f.concept_id,
        "report_id": f.report_id,
        "stage": f.stage,
        "status": act.status(state, f.reviewed_at is not None, now),
        "recheck_due_at": iso(f.recheck_due_at),
        "verdict": f.verdict,
        "created_at": iso(f.created_at),
        "completed_at": iso(f.completed_at),
        "reviewed_at": iso(f.reviewed_at),
        "summary": act.summary(activity, state, f.teacher_rubric) if activity else None,
    }
    if staff:
        out["verdict_note"] = f.verdict_note
        out["teacher_rubric"] = f.teacher_rubric
    return out


def _names(db: Session, ids) -> Dict[str, str]:
    ids = list(set(ids))
    if not ids:
        return {}
    return {u.id: u.full_name for u in db.query(UserDB.id, UserDB.full_name).filter(UserDB.id.in_(ids)).all()}


# ---------------------------------------------------------------------------------------------------------------
# Activities
# ---------------------------------------------------------------------------------------------------------------
@router.get("/activities")
def list_activities(request: Request, concept_id: Optional[str] = None, user: UserDB = Depends(require_staff)):
    lang = request_language(request)
    chosen = act.for_concept(canonical_id(concept_id)) if concept_id else act.all_activities()
    return [{"id": a["id"], "title": act.tr(a["title"], lang), "summary": act.tr(a.get("summary"), lang),
             "applies_to": a.get("applies_to", []), "recheck_after_days": a.get("recheck_after_days", 7)}
            for a in chosen]


# ---------------------------------------------------------------------------------------------------------------
# Staff: assign, review, unlock, queue
# ---------------------------------------------------------------------------------------------------------------
@router.post("")
def create_followups(body: FollowupCreate, request: Request, db: Session = Depends(get_db),
                     user: UserDB = Depends(require_staff)):
    activity = act.get(body.activity_id)
    if activity is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    concept_id = canonical_id(body.concept_id) if body.concept_id else None
    if concept_id and concept_id not in activity.get("applies_to", []):
        raise HTTPException(status_code=422, detail="This activity does not check that topic")
    topic = concept_id or next(iter(activity.get("applies_to", [])), None)
    report = None
    if body.report_id:
        report = reports_for_topic(db, user, topic).filter_by(id=body.report_id).first()
        if report is None or len(body.student_ids) != 1 or report.student_id != body.student_ids[0]:
            raise HTTPException(status_code=422, detail="Choose a report for this student, grade and subject")
    created, skipped = [], []
    for sid in dict.fromkeys(body.student_ids):
        ensure_can_view_student(db, user, sid)
        student = db.query(UserDB.role).filter_by(id=sid).first()
        if not student or student[0] != "STUDENT":
            raise HTTPException(status_code=404, detail="Not found")
        ensure_teaches_topic(db, user, sid, topic)
        open_one = (_visible_followups(db, user).with_entities(FollowupDB.id)
                    .filter(FollowupDB.student_id == sid, FollowupDB.activity_id == activity["id"],
                            FollowupDB.stage.in_(OPEN_STAGES))
                    .first())
        if open_one:
            skipped.append({"student_id": sid, "followup_id": open_one[0], "reason": "already_open"})
            continue
        f = FollowupDB(student_id=sid, teacher_id=user.id, activity_id=activity["id"], concept_id=topic,
                       report_id=report.id if report else _latest_report_id(db, user, sid, topic), stage="verify", answers={})
        db.add(f)
        db.flush()
        created.append(f.id)
    db.commit()
    return {"created": created, "skipped": skipped}


def _latest_report_id(db: Session, user: UserDB, student_id: str, topic) -> Optional[str]:
    row = (reports_for_topic(db, user, topic).with_entities(DiagnosticReportDB.id)
           .filter(DiagnosticReportDB.student_id == student_id)
           .order_by(DiagnosticReportDB.created_at.desc()).first())
    return row[0] if row else None


@router.post("/{followup_id}/review")
def review_followup(followup_id: str, body: FollowupReview, request: Request, db: Session = Depends(get_db),
                    user: UserDB = Depends(require_staff)):
    f = _load(db, user, followup_id)
    activity = _activity(f)
    if body.verdict is not None:
        if body.verdict not in act.VERDICTS:
            raise HTTPException(status_code=422, detail="Unknown verdict")
        if not (f.answers or {}) and body.verdict != "dismissed":
            raise HTTPException(status_code=409, detail="The student has not done the check yet")
        f.verdict = body.verdict
    if body.note is not None:
        f.verdict_note = " ".join(body.note.split())[:1000] or None
    if body.rubric is not None:
        ids = {c["id"] for c in activity["rubric"]}
        if set(body.rubric) - ids:
            raise HTTPException(status_code=422, detail="Unknown rubric check")
        f.teacher_rubric = {k: bool(v) for k, v in body.rubric.items()}
    now = utcnow()
    if f.verdict == "dismissed" and f.stage != "done":
        # The teacher saw no real problem: the loop stops here.
        f.stage, f.completed_at = "done", now
    if body.close:
        if f.stage != "done":
            raise HTTPException(status_code=409, detail="The student has not finished yet")
        f.reviewed_at = now
    db.commit()
    return _detail(db, f, user, request_language(request))


@router.post("/{followup_id}/unlock-recheck")
def unlock_recheck(followup_id: str, request: Request, db: Session = Depends(get_db),
                   user: UserDB = Depends(require_staff)):
    """Opens the recheck before the week is up (recorded, so the report can say it came early)."""
    f = _load(db, user, followup_id)
    if f.stage != "recheck":
        raise HTTPException(status_code=409, detail="The recheck is not next")
    f.recheck_early = True
    db.commit()
    return _detail(db, f, user, request_language(request))


@router.get("/queue")
def queue(request: Request, class_id: Optional[str] = None, db: Session = Depends(get_db),
          user: UserDB = Depends(require_staff)):
    """
    The teacher's list of what to do next: students whose latest report shows a finding an activity can check and
    who have no follow-up on it since; follow-ups to give a verdict on; rechecks due; finished loops to close.
    """
    lang, now = request_language(request), utcnow()
    in_scope = student_ids_in_scope(db, user, class_id)
    active = _visible_followups(db, user).filter(FollowupDB.student_id.in_(in_scope))
    reports = class_reports(db, user, class_id)
    if class_id:
        active = active.filter(FollowupDB.report_id.in_(reports.with_entities(DiagnosticReportDB.id)) |
                               (FollowupDB.report_id.is_(None) &
                                FollowupDB.concept_id.in_(class_topics(db, user, class_id))))
    followups = active.order_by(FollowupDB.created_at.desc()).limit(2000).all()
    latest = {}
    for r in reports.order_by(DiagnosticReportDB.created_at.desc()).limit(QUEUE_REPORT_SCAN):
        latest.setdefault((r.student_id, r.grade_level, r.subject), r)
    names = _names(db, [r.student_id for r in latest.values()] + [f.student_id for f in followups])

    needs_check = []
    for report in latest.values():
        sid = report.student_id
        for activity in act.all_activities():
            topics = [d for d in report.diagnoses_matrix or [] if isinstance(d, dict)
                      and canonical_id(d.get("concept_id")) in activity.get("applies_to", [])
                      and d.get("status") in NEEDS_CHECK]
            if not topics:
                continue
            done_since = any(f.student_id == sid and f.activity_id == activity["id"]
                             and (f.stage in OPEN_STAGES or (f.created_at and f.created_at >= report.created_at))
                             for f in followups)
            if done_since:
                continue
            worst = min(topics, key=lambda d: d.get("score") or 0)
            needs_check.append({
                "student_id": sid, "student_name": names.get(sid), "report_id": report.id,
                "report_date": iso(report.created_at), "activity_id": activity["id"],
                "title": act.tr(activity["title"], lang), "concept_id": canonical_id(worst.get("concept_id")),
                "topics": [{"concept_id": canonical_id(d.get("concept_id")), "concept_name": d.get("concept_name"),
                            "status": d.get("status"), "score": d.get("score")} for d in topics],
            })

    groups: Dict[str, list] = {"to_verdict": [], "waiting": [], "recheck_due": [], "to_review": [], "finished": []}
    for f in followups:
        brief = _brief(f, act.get(f.activity_id), lang, now, True, names)
        st = brief["status"]
        if st == "closed":
            if len(groups["finished"]) < FINISHED_SHOWN:
                groups["finished"].append(brief)
        elif st == "to_review":
            groups["to_review"].append(brief)
        elif st == "recheck_ready":
            groups["recheck_due"].append(brief)
        elif f.verdict is None and (brief["summary"] or {}).get("check_suggests"):
            groups["to_verdict"].append(brief)
        else:
            groups["waiting"].append(brief)
    return {"needs_check": needs_check, **groups}


# ---------------------------------------------------------------------------------------------------------------
# Everyone: lists and the loop itself
# ---------------------------------------------------------------------------------------------------------------
@router.get("/mine")
def my_followups(request: Request, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    lang, now = request_language(request), utcnow()
    rows = db.query(FollowupDB).filter_by(student_id=user.id).order_by(FollowupDB.created_at.desc()).limit(50).all()
    return [_brief(f, act.get(f.activity_id), lang, now, False) for f in rows]


@router.get("/student/{student_id}")
def student_followups(student_id: str, request: Request, db: Session = Depends(get_db),
                      user: UserDB = Depends(get_current_user)):
    """A student's follow-ups, newest first: the concept history for their teachers and parents."""
    ensure_can_view_student(db, user, student_id)
    lang, now = request_language(request), utcnow()
    rows = _visible_followups(db, user).filter_by(student_id=student_id).order_by(FollowupDB.created_at.desc()).limit(50).all()
    staff = user.role in STAFF_ROLES
    return [_brief(f, act.get(f.activity_id), lang, now, staff) for f in rows]


def followups_for_report(db: Session, report: DiagnosticReportDB, viewer: UserDB, lang: str) -> list:
    """Follow-ups started from this report, for the report page (staff and parents)."""
    rows = (_visible_followups(db, viewer).filter_by(report_id=report.id).order_by(FollowupDB.created_at.desc()).limit(10).all())
    now = utcnow()
    return [_brief(f, act.get(f.activity_id), lang, now, viewer.role in STAFF_ROLES) for f in rows]


def _detail(db: Session, f: FollowupDB, user: UserDB, lang: str) -> dict:
    activity = _activity(f)
    staff = user.role in STAFF_ROLES
    now = utcnow()
    out = _brief(f, activity, lang, now, staff, _names(db, [f.student_id]))
    out["is_student"] = user.id == f.student_id
    # Parents follow progress in the summary; the questions and answers are for the student and staff.
    out["loop"] = act.view(activity, _state(f), lang, staff, now) if staff or user.id == f.student_id else None
    return out


@router.get("/{followup_id}")
def get_followup(followup_id: str, request: Request, db: Session = Depends(get_db),
                 user: UserDB = Depends(get_current_user)):
    return _detail(db, _load(db, user, followup_id), user, request_language(request))


@router.post("/{followup_id}/answer")
def answer_followup(followup_id: str, body: FollowupAnswer, request: Request, db: Session = Depends(get_db),
                    user: UserDB = Depends(get_current_user)):
    f = _load(db, user, followup_id)
    if user.id != f.student_id:
        raise HTTPException(status_code=403, detail="Only the student can answer")
    activity = _activity(f)
    now = utcnow()
    try:
        result = act.answer(activity, _state(f), body.item_id, option_id=body.option_id, text=body.text,
                            explanation=body.explanation, used_hint=body.used_hint, now=now, seed=f.id)
    except act.ActivityError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    state = result["state"]
    f.answers = state["answers"]
    f.teach_skipped = bool(state.get("teach_skipped"))
    f.recheck_item_id = state.get("recheck_item_id")
    f.recheck_due_at = state.get("recheck_due_at")
    if state["stage"] == "done" and f.stage != "done":
        f.completed_at = now
    f.stage = state["stage"]
    db.commit()
    lang = request_language(request)
    feedback = dict(result["feedback"])
    for key in ("cue", "solution"):
        if key in feedback:
            feedback[key] = act.tr(feedback[key], lang)
    return {"feedback": feedback, "followup": _detail(db, f, user, lang)}
