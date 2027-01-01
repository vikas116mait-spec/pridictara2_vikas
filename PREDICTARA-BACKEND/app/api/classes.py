"""
Classes and assignments.

Admins assign a teacher and enrol students in each subject class. Students can join by code.
A teacher sets assignments for a class: a skill check on a
chapter or a topic, or a lesson on one topic. Whether a student has done an assignment is worked out from what they
actually did (a finished skill check after the assignment was set, a completed lesson), so nothing extra is stored.
"""

import secrets
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import (
    STAFF_ROLES,
    can_manage_class,
    class_in_scope,
    get_current_user,
    require_admin,
    require_staff,
    student_ids_in_scope,
    teacher_classes,
)
from app.core.config import settings
from app.core.database import get_db, iso, utcnow
from app.core.rate_limit import SharedSlidingWindowLimiter
from app.models.db_models import (
    AssessmentAttemptDB,
    AssignmentDB,
    ChapterDB,
    ClassDB,
    ClassMemberDB,
    CurriculumRecordDB,
    DiagnosticReportDB,
    ModuleCompletionDB,
    UserDB,
)
from app.models.schemas import offered_class, offered_classes_text
from app.services.bank_tests import bank_options, bank_target
from app.services.graph import canonical_id, concept_exists, find_chapter, level_offered

router = APIRouter(tags=["classes"])

# Wrong class codes per student per hour: codes are short enough to type, so guessing must be slowed down.
join_code_limiter = SharedSlidingWindowLimiter("join_code", settings.JOIN_CODE_MAX_FAILURES, 3600)

KINDS = ("skill_check", "lesson")
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I, which are easy to mix up


def _subject(value):
    if value is None:
        return None
    value = value.strip()
    return "Mathematics" if value.casefold() in {"math", "maths"} else value


def _curriculum_subject(db: Session, grade: int, subject: str) -> str:
    """Use the same grade and subject pairs that populate the class form."""
    offered = db.query(ChapterDB.subject).filter_by(class_level=grade).distinct()
    for (name,) in offered:
        if name and name.casefold() == subject.casefold():
            return name
    raise HTTPException(422, "Choose a subject available for this grade.")


class ClassCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    grade_level: int = 6
    subject: str = Field(default="Mathematics", min_length=1, max_length=100)
    teacher_id: Optional[str] = Field(default=None, max_length=36)

    _subject_name = field_validator("subject")(_subject)
    _class = field_validator("grade_level")(offered_class)

    @field_validator("name", "subject")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class ClassUpdate(BaseModel):
    weekly_summaries: Optional[bool] = None
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    grade_level: Optional[int] = None
    subject: Optional[str] = Field(default=None, min_length=1, max_length=100)
    teacher_id: Optional[str] = Field(default=None, max_length=36)

    _subject_name = field_validator("subject")(_subject)
    _class = field_validator("grade_level")(offered_class)


class StudentsRequest(BaseModel):
    student_ids: List[str] = Field(min_length=1, max_length=200)


class JoinRequest(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class AssignmentCreate(BaseModel):
    student_ids: Optional[List[str]] = Field(default=None, min_length=1, max_length=200)
    chapter_ids: Optional[List[str]] = Field(default=None, min_length=2, max_length=20)
    kind: str = Field(pattern="^(skill_check|lesson)$")
    chapter_id: Optional[str] = Field(default=None, max_length=100)
    concept_id: Optional[str] = Field(default=None, max_length=100)
    title: Optional[str] = Field(default=None, max_length=200)
    note: Optional[str] = Field(default=None, max_length=2000)
    due_at: Optional[datetime] = None


# -------------------------------------------------------------
# Helpers
# -------------------------------------------------------------
def _new_code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
        if not db.query(ClassDB.id).filter_by(join_code=code).first():
            return code


def _naive_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = (dt - dt.utcoffset()).replace(tzinfo=None)
    return dt


def _teacher_for(db: Session, school_id, teacher_id, *, existing=False):
    if not teacher_id:
        raise HTTPException(422, "Choose a teacher for this class.")
    query = db.query(UserDB).filter_by(id=teacher_id, role="TEACHER")
    if existing or school_id:
        query = query.filter_by(school_id=school_id)
    teacher = query.with_for_update().first()
    if not teacher:
        raise HTTPException(422, "Choose a teacher in this school.")
    return teacher


def _manageable(db: Session, user: UserDB, class_id: str) -> ClassDB:
    klass = class_in_scope(db, user, class_id)
    if not can_manage_class(user, klass):
        raise HTTPException(status_code=403, detail="Only the class teacher or an admin can change this class")
    return klass


def _member_ids(db: Session, class_id: str) -> List[str]:
    return [sid for (sid,) in db.query(ClassMemberDB.student_id).filter_by(class_id=class_id)]


def _names(db: Session, ids) -> Dict[str, str]:
    ids = [i for i in set(ids) if i]
    if not ids:
        return {}
    return {u.id: u.full_name for u in db.query(UserDB).filter(UserDB.id.in_(ids))}


def _target_names(db: Session, assignments: List[AssignmentDB]) -> Dict[str, str]:
    """{assignment id: what it covers ("Ch 7: Fractions" or a topic name)}, with at most two queries for all."""
    concept_ids = {a.concept_id for a in assignments if a.concept_id}
    chapter_refs = {a.chapter_id.lower() for a in assignments if not a.concept_id and a.chapter_id}
    concepts = dict(
        db.query(CurriculumRecordDB.id, CurriculumRecordDB.name).filter(CurriculumRecordDB.id.in_(concept_ids)).all()
    ) if concept_ids else {}
    chapters: Dict[str, ChapterDB] = {}
    if chapter_refs:
        rows = db.query(ChapterDB).filter(
            func.lower(ChapterDB.id).in_(chapter_refs) | func.lower(ChapterDB.prefix).in_(chapter_refs)).all()
        for ch in sorted(rows, key=lambda c: c.id):  # an id match wins over a prefix match
            chapters.setdefault(ch.prefix.lower(), ch)
        for ch in rows:
            chapters[ch.id.lower()] = ch
    out = {}
    for a in assignments:
        if a.chapter_ids:
            out[a.id] = f"{len(a.chapter_ids)} chapters"
        elif a.concept_id:
            out[a.id] = concepts.get(a.concept_id) or a.concept_id
        elif a.chapter_id:
            ch = chapters.get(a.chapter_id.lower())
            out[a.id] = f"Ch {ch.number}: {ch.name}" if ch else a.chapter_id
        else:
            out[a.id] = ""
    return out


def _target_name(db: Session, a: AssignmentDB) -> str:
    return _target_names(db, [a])[a.id]


def assignment_statuses(db: Session, assignments: List[AssignmentDB], student_ids: List[str]) -> Dict[str, Dict[str, dict]]:
    """
    {assignment id: {student id: {"status": "done" | "started" | "not_started", "done_at"}}}, from what the
    students actually did. A skill check counts once finished after the assignment was set; a lesson counts when
    completed (even before, since the topic is then already learned). At most two queries however many assignments.
    """
    out = {a.id: {sid: {"status": "not_started", "done_at": None} for sid in student_ids
                  if a.recipient_ids is None or sid in a.recipient_ids} for a in assignments}
    if not student_ids or not assignments:
        return out
    checks = [a for a in assignments if a.kind == "skill_check"]
    if checks:
        attempts = db.query(
            AssessmentAttemptDB.user_id, AssessmentAttemptDB.completed_at,
            AssessmentAttemptDB.selected_concept_id, AssessmentAttemptDB.selected_chapter_id, AssessmentAttemptDB.chapter_ids,
        ).filter(
            AssessmentAttemptDB.user_id.in_(student_ids),
            AssessmentAttemptDB.completed_at >= min(a.created_at for a in checks),
        ).all()
        for a in checks:
            st = out[a.id]
            for sid, when, concept, chapter, chapters in attempts:
                if sid not in st or when is None or when < a.created_at:
                    continue
                if a.chapter_ids:
                    if set(chapters or []) != set(a.chapter_ids):
                        continue
                elif (concept != a.concept_id) if a.concept_id else (chapter != a.chapter_id or concept is not None):
                    continue
                row = st[sid]
                if row["done_at"] is None or when < row["done_at"]:
                    st[sid] = {"status": "done", "done_at": when}
    lessons = [a for a in assignments if a.kind != "skill_check"]
    if lessons:
        rows = db.query(ModuleCompletionDB).filter(ModuleCompletionDB.user_id.in_(student_ids)).all()
        for a in lessons:
            concept = canonical_id(a.concept_id)
            st = out[a.id]
            for m in rows:
                if m.user_id not in st or canonical_id(m.concept_id) != concept:
                    continue
                if m.status == "completed":
                    st[m.user_id] = {"status": "done", "done_at": m.completed_at or m.updated_at}
                elif st[m.user_id]["status"] != "done" and (m.progress_percent or 0) > 0:
                    st[m.user_id] = {"status": "started", "done_at": None}
    return out


def assignment_status(db: Session, a: AssignmentDB, student_ids: List[str]) -> Dict[str, dict]:
    """assignment_statuses for one assignment: {student id: {"status", "done_at"}}."""
    return assignment_statuses(db, [a], student_ids)[a.id]


def _assignment_view(db: Session, a: AssignmentDB, statuses: Optional[Dict[str, dict]] = None,
                     target_name: Optional[str] = None) -> dict:
    view = {
        "id": a.id, "class_id": a.class_id, "title": a.title, "kind": a.kind, "chapter_id": a.chapter_id,
        "concept_id": a.concept_id, "target_name": target_name if target_name is not None else _target_name(db, a),
        "note": a.note, "chapter_ids": a.chapter_ids,
        "due_at": iso(a.due_at), "created_at": iso(a.created_at),
        "overdue": bool(a.due_at and a.due_at < utcnow()),
    }
    if statuses is not None:
        view["targeted"] = a.recipient_ids is not None
        view["done"] = sum(1 for s in statuses.values() if s["status"] == "done")
        view["started"] = sum(1 for s in statuses.values() if s["status"] == "started")
        view["students"] = len(statuses)
    return view


def _member_counts(db: Session, class_ids: List[str]) -> Dict[str, int]:
    if not class_ids:
        return {}
    return dict(db.query(ClassMemberDB.class_id, func.count(ClassMemberDB.id))
                .filter(ClassMemberDB.class_id.in_(class_ids)).group_by(ClassMemberDB.class_id).all())


def _class_view(db: Session, klass: ClassDB, user: UserDB, teacher_names: Optional[Dict[str, str]] = None,
                member_counts: Optional[Dict[str, int]] = None) -> dict:
    teacher_names = teacher_names if teacher_names is not None else _names(db, [klass.teacher_id])
    member_counts = member_counts if member_counts is not None else _member_counts(db, [klass.id])
    staff = user.role in STAFF_ROLES
    return {
        "id": klass.id, "name": klass.name, "grade_level": klass.grade_level, "subject": klass.subject,
        "school_id": klass.school_id if user.role == "ADMIN" else None,
        "teacher_id": klass.teacher_id, "teacher_name": teacher_names.get(klass.teacher_id),
        "student_count": member_counts.get(klass.id, 0),
        # The join code is for staff to hand out; students don't need to see it again.
        "join_code": klass.join_code if staff and klass.teacher_id else None,
        "can_manage": staff and can_manage_class(user, klass),
        "mine": klass.teacher_id == user.id,
        "weekly_summaries": bool(klass.weekly_since) if staff else None,
    }


# -------------------------------------------------------------
# Classes
# -------------------------------------------------------------
@router.get("/classes")
def list_classes(user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Admins see their school, teachers their assigned classes and students their enrolments."""
    if user.role == "TEACHER":
        classes = teacher_classes(db, user).order_by(ClassDB.grade_level, ClassDB.name).all()
    elif user.role == "ADMIN":
        q = db.query(ClassDB)
        if user.school_id:
            q = q.filter(ClassDB.school_id == user.school_id)
        classes = q.order_by(ClassDB.grade_level, ClassDB.name).all()
    elif user.role == "STUDENT":
        ids = db.query(ClassMemberDB.class_id).filter_by(student_id=user.id)
        classes = db.query(ClassDB).filter(ClassDB.school_id == user.school_id, ClassDB.id.in_(ids)).order_by(ClassDB.name).all()
    else:
        classes = []
    names = _names(db, [c.teacher_id for c in classes])
    counts = _member_counts(db, [c.id for c in classes])
    views = [_class_view(db, c, user, names, counts) for c in classes]
    views.sort(key=lambda v: (not v["mine"],))
    return {"classes": views}


@router.get("/teacher/roster")
def roster(user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    """Only admins see unassigned students or the full list of a student’s teachers."""
    scope = student_ids_in_scope(db, user)
    students = db.query(UserDB.id, UserDB.full_name, UserDB.grade_level, UserDB.section).filter(
        UserDB.id.in_(scope)).order_by(UserDB.full_name, UserDB.id).all()
    result = {s.id: {**s._asdict(), "classes": []} for s in students}
    rows = db.query(ClassMemberDB.student_id, ClassDB).join(ClassDB, ClassDB.id == ClassMemberDB.class_id).filter(
        ClassMemberDB.student_id.in_(scope))
    if user.role == "TEACHER":
        rows = rows.filter(ClassDB.teacher_id == user.id)
    if user.role != "ADMIN" or user.school_id:
        rows = rows.filter(ClassDB.school_id == user.school_id)
    rows = rows.order_by(ClassDB.name).all()
    names = _names(db, [k.teacher_id for _, k in rows])
    for sid, k in rows:
        if sid in result:
            result[sid]["classes"].append({"id": k.id, "name": k.name, "subject": k.subject,
                                          "teacher_name": names.get(k.teacher_id), "mine": k.teacher_id == user.id})
    return {"students": list(result.values())}


@router.post("/classes", status_code=201)
def create_class(payload: ClassCreate, user: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    subject = _curriculum_subject(db, payload.grade_level, payload.subject)
    teacher = _teacher_for(db, user.school_id, payload.teacher_id)
    klass = ClassDB(
        name=payload.name, grade_level=payload.grade_level, subject=subject, teacher_id=teacher.id,
        school_id=teacher.school_id, join_code=_new_code(db),
    )
    db.add(klass)
    db.commit()
    db.refresh(klass)
    return {"message": f"Class {klass.name} created.", "class": _class_view(db, klass, user)}


@router.put("/classes/{class_id}")
def update_class(class_id: str, payload: ClassUpdate, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    if payload.weekly_summaries is not None:
        klass.weekly_since = (klass.weekly_since or utcnow()) if payload.weekly_summaries else None
    if payload.name is not None:
        if user.role != "ADMIN":
            raise HTTPException(403, "Only an admin can rename classes.")
        klass.name = payload.name.strip() or klass.name
    if payload.grade_level not in (None, klass.grade_level) or payload.subject not in (None, klass.subject):
        raise HTTPException(422, "Create a new class for another grade or subject.")
    if "teacher_id" in payload.model_fields_set:
        if user.role != "ADMIN":
            raise HTTPException(403, "Only an admin can assign teachers")
        next_teacher = _teacher_for(db, klass.school_id, payload.teacher_id, existing=True)
        if next_teacher.id != klass.teacher_id:
            klass.teacher_id = next_teacher.id
            klass.join_code = _new_code(db)
    db.commit()
    return {"message": "Class updated.", "class": _class_view(db, klass, user)}


@router.delete("/classes/{class_id}")
def delete_class(class_id: str, user: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    db.query(AssignmentDB).filter_by(class_id=class_id).delete(synchronize_session=False)
    db.query(ClassMemberDB).filter_by(class_id=class_id).delete(synchronize_session=False)
    db.delete(klass)
    db.commit()
    return {"message": "Class deleted. Students keep their accounts and results."}


@router.post("/classes/{class_id}/code")
def reset_join_code(class_id: str, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    klass.join_code = _new_code(db)
    db.commit()
    return {"join_code": klass.join_code}


@router.get("/classes/{class_id}")
def class_detail(class_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Staff: roster with each student's latest result, and assignments with how many are done. Students: their view."""
    if user.role == "STUDENT":
        klass = db.query(ClassDB).filter_by(id=class_id).first()
        if klass is None or klass.school_id != user.school_id or not db.query(ClassMemberDB).filter_by(class_id=class_id, student_id=user.id).first():
            raise HTTPException(status_code=404, detail="Class not found")
        assignments = db.query(AssignmentDB).filter_by(class_id=class_id).order_by(AssignmentDB.created_at.desc()).all()
        assignments = [a for a in assignments if a.recipient_ids is None or user.id in a.recipient_ids]
        statuses = assignment_statuses(db, assignments, [user.id])
        targets = _target_names(db, assignments)
        return {"class": _class_view(db, klass, user),
                "assignments": [{**_assignment_view(db, a, target_name=targets[a.id]), **statuses[a.id][user.id]}
                                for a in assignments]}
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=404, detail="Class not found")

    klass = class_in_scope(db, user, class_id)
    members = [sid for (sid,) in student_ids_in_scope(db, user, class_id)]
    users = {u.id: u for u in db.query(UserDB).filter(UserDB.id.in_(members))} if members else {}
    latest: Dict[str, object] = {}
    counts: Dict[str, int] = {}
    if members:
        # Only the columns the roster shows: a whole report row carries the full written reports and matrices.
        for r in db.query(DiagnosticReportDB.student_id, DiagnosticReportDB.id, DiagnosticReportDB.created_at,
                          DiagnosticReportDB.evidence_summary, DiagnosticReportDB.weak_concepts,
                          DiagnosticReportDB.prerequisite_gaps).filter(
                DiagnosticReportDB.student_id.in_(members), DiagnosticReportDB.grade_level == klass.grade_level,
                DiagnosticReportDB.subject == klass.subject).order_by(DiagnosticReportDB.created_at.desc()):
            counts[r.student_id] = counts.get(r.student_id, 0) + 1
            latest.setdefault(r.student_id, r)
    assignments = db.query(AssignmentDB).filter_by(class_id=class_id).order_by(AssignmentDB.created_at.desc()).all()
    statuses = assignment_statuses(db, assignments, members)
    targets = _target_names(db, assignments)
    roster = []
    for sid in members:
        u = users.get(sid)
        if u is None:
            continue
        rep = latest.get(sid)
        acc = (rep.evidence_summary or {}).get("accuracy") if rep else None
        roster.append({
            "id": sid, "full_name": u.full_name, "email": u.email,
            "latest_accuracy": acc, "latest_report_id": rep.id if rep else None,
            "last_active": iso(rep.created_at) if rep else None, "skill_checks": counts.get(sid, 0),
            "weak_topics": len((rep.weak_concepts or []) + (rep.prerequisite_gaps or [])) if rep else 0,
            "assignments_total": sum(sid in st for st in statuses.values()),
            "assignments_done": sum(sid in st and st[sid]["status"] == "done" for st in statuses.values()),
        })
    roster.sort(key=lambda r: r["full_name"].lower())
    return {
        "class": _class_view(db, klass, user),
        "students": roster,
        "assignments": [
            {**_assignment_view(db, a, statuses[a.id], targets[a.id]),
             "by_student": {sid: s["status"] for sid, s in statuses[a.id].items()}}
            for a in assignments
        ],
    }


@router.post("/classes/{class_id}/students")
def add_students(class_id: str, payload: StudentsRequest, user: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    current = set(_member_ids(db, class_id))
    added = 0
    for sid in dict.fromkeys(payload.student_ids):
        student = db.query(UserDB).filter_by(id=sid).first()
        if student is None or student.role != "STUDENT" or student.school_id != klass.school_id or student.grade_level != klass.grade_level:
            raise HTTPException(status_code=422, detail="Choose students in the same school and grade")
        if sid not in current:
            db.add(ClassMemberDB(class_id=class_id, student_id=sid))
            current.add(sid)
            added += 1
    db.commit()
    return {"message": f"{added} student{'' if added == 1 else 's'} added.", "added": added}


@router.get("/classes/{class_id}/candidates")
def class_candidates(class_id: str, user: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    """Students of the school who are not in this class yet, for the 'add students' picker."""
    klass = class_in_scope(db, user, class_id)
    members = set(_member_ids(db, class_id))
    q = db.query(UserDB).filter_by(role="STUDENT", grade_level=klass.grade_level)
    q = q.filter(UserDB.school_id == klass.school_id) if klass.school_id else q.filter(UserDB.school_id.is_(None))
    return {"students": [
        {"id": u.id, "full_name": u.full_name, "email": u.email, "grade_level": u.grade_level, "section": u.section}
        for u in q.order_by(UserDB.full_name).all() if u.id not in members
    ]}


@router.delete("/classes/{class_id}/students/{student_id}")
def remove_student(class_id: str, student_id: str, user: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    n = db.query(ClassMemberDB).filter_by(class_id=class_id, student_id=student_id).delete(synchronize_session=False)
    if not n:
        raise HTTPException(status_code=404, detail="That student is not in this class")
    klass.join_code = _new_code(db)
    db.commit()
    return {"message": "Student removed. The class now has a new join code."}


@router.post("/classes/join")
def join_class(payload: JoinRequest, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """A student joins a class of their own school with the code their teacher gave them."""
    if user.role != "STUDENT":
        raise HTTPException(status_code=403, detail="Only students join classes with a code")
    if join_code_limiter.is_limited(user.id):
        raise HTTPException(status_code=429, detail="Too many wrong codes. Please try again in an hour.",
                            headers={"Retry-After": str(max(join_code_limiter.retry_after(user.id), 1))})
    klass = db.query(ClassDB).filter_by(join_code=payload.code.strip().upper()).first()
    # Same message for a wrong code and another school's code, so codes can't be probed across schools.
    if (klass is None or klass.school_id != user.school_id or klass.grade_level != user.grade_level
            or not klass.teacher_id):
        join_code_limiter.hit(user.id)
        raise HTTPException(status_code=404, detail="No class with that code. Check it with your teacher.")
    if not db.query(ClassMemberDB).filter_by(class_id=klass.id, student_id=user.id).first():
        db.add(ClassMemberDB(class_id=klass.id, student_id=user.id))
        db.commit()
    return {"message": f"You joined {klass.name}.", "class": _class_view(db, klass, user)}


# -------------------------------------------------------------
# Assignments
# -------------------------------------------------------------
@router.post("/classes/{class_id}/assignments/scoped", status_code=201)
@router.post("/classes/{class_id}/assignments", status_code=201)
def create_assignment(class_id: str, payload: AssignmentCreate, user: UserDB = Depends(require_staff),
                      db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    recipients = None
    if payload.student_ids is not None:
        recipients = list(dict.fromkeys(payload.student_ids))
        if not set(recipients) <= set(_member_ids(db, class_id)):
            raise HTTPException(422, "Select only students currently in this class.")
    chapters = None
    if payload.chapter_ids:
        if payload.kind != "skill_check" or payload.chapter_id or payload.concept_id:
            raise HTTPException(422, "Choose one scope for a combined skill check.")
        target = bank_target(db, "chapters", klass.grade_level, klass.subject, chapter_ids=",".join(payload.chapter_ids))
        stats = bank_options(db, target)
        if sum(stats["mix"].values()) < stats["minimum"]:
            raise HTTPException(409, "Approve more questions for these chapters before assigning this test.")
        chapters = target["chapter_ids"]
    concept_id = canonical_id(payload.concept_id) if payload.concept_id else None
    chapter_id = payload.chapter_id
    if payload.kind == "lesson" and not concept_id:
        raise HTTPException(status_code=422, detail="Pick the topic for the lesson")
    if payload.kind == "skill_check" and not (concept_id or chapter_id or chapters):
        raise HTTPException(status_code=422, detail="Pick a chapter or a topic for the skill check")
    if concept_id and not concept_exists(db, concept_id):
        raise HTTPException(status_code=422, detail="Unknown topic")
    not_offered = f"Only chapters and topics of {offered_classes_text()} can be set."
    if chapter_id:
        chapter = find_chapter(db, chapter_id)
        if chapter is None:
            raise HTTPException(status_code=422, detail="Unknown chapter")
        if not level_offered(chapter.class_level):
            raise HTTPException(status_code=422, detail=not_offered)
        if chapter.class_level != klass.grade_level or chapter.subject != klass.subject:
            raise HTTPException(422, "Choose a chapter for this grade and subject.")
        chapter_id = chapter.id
    if concept_id:
        rec = db.query(CurriculumRecordDB.chapter_id, CurriculumRecordDB.class_level, CurriculumRecordDB.subject).filter_by(id=concept_id).first()
        if rec is not None and not level_offered(rec.class_level):
            raise HTTPException(status_code=422, detail=not_offered)
        if rec and (rec.class_level != klass.grade_level or rec.subject != klass.subject
                    or (chapter_id and rec.chapter_id != chapter_id)):
            raise HTTPException(422, "Choose a matching topic for this class.")
        if not chapter_id:
            chapter_id = rec[0] if rec else None
    due = _naive_utc(payload.due_at)
    if due and due < utcnow() - timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="The due date is in the past")
    a = AssignmentDB(recipient_ids=recipients, chapter_ids=chapters, class_id=klass.id, created_by=user.id, kind=payload.kind, chapter_id=chapter_id,
                     concept_id=concept_id if (payload.kind == "lesson" or payload.concept_id) else None,
                     note=(payload.note or "").strip() or None, due_at=due, title="")
    target = _target_name(db, a)
    a.title = (payload.title or "").strip() or (f"Skill check: {target}" if a.kind == "skill_check" else f"Lesson: {target}")
    db.add(a)
    db.commit()
    db.refresh(a)
    return {"message": "Assignment set.", "assignment": _assignment_view(db, a, assignment_status(db, a, _member_ids(db, class_id)))}


@router.delete("/assignments/{assignment_id}")
def delete_assignment(assignment_id: str, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    a = db.query(AssignmentDB).filter_by(id=assignment_id).first()
    if a is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    _manageable(db, user, a.class_id)
    db.delete(a)
    db.commit()
    return {"message": "Assignment removed."}


@router.get("/student/assignments")
def my_assignments(user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """A student's assignments from all their classes, with their own status: unfinished first, soonest due first."""
    if user.role != "STUDENT":
        return {"assignments": []}
    class_ids = [c for (c,) in db.query(ClassMemberDB.class_id).filter_by(student_id=user.id)]
    if not class_ids:
        return {"assignments": []}
    classes = {c.id: c for c in db.query(ClassDB).filter(ClassDB.school_id == user.school_id, ClassDB.id.in_(class_ids))}
    class_ids = list(classes)
    assignments = db.query(AssignmentDB).filter(AssignmentDB.class_id.in_(class_ids)).all()
    statuses = assignment_statuses(db, assignments, [user.id])
    targets = _target_names(db, assignments)
    # Older classes may have work in another subject. Open the actual chapter's subject.
    subjects = dict(db.query(ChapterDB.id, ChapterDB.subject).filter(
        ChapterDB.id.in_({a.chapter_id for a in assignments if a.chapter_id})).all())
    out = []
    for a in assignments:
        if user.id not in statuses[a.id]:
            continue
        status = statuses[a.id][user.id]
        out.append({**_assignment_view(db, a, target_name=targets[a.id]), "class_name": classes[a.class_id].name,
                    "grade_level": classes[a.class_id].grade_level, "subject": subjects.get(a.chapter_id, classes[a.class_id].subject), "status": status["status"],
                    "done_at": iso(status["done_at"])})
    far = "9999"
    out.sort(key=lambda v: (v["status"] == "done", v["due_at"] or far, v["created_at"] or ""))
    return {"assignments": out}
