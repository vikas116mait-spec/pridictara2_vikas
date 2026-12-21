"""
Classes and assignments.

A class (for example 6-A Mathematics) belongs to a school and has one teacher and any number of students. Admins
manage every class in their school; a teacher manages the classes they teach; other staff in the school can look.
Students join with the class code or are added by staff. A teacher sets assignments for a class: a skill check on a
chapter or a topic, or a lesson on one topic. Whether a student has done an assignment is worked out from what they
actually did (a finished skill check after the assignment was set, a completed lesson), so nothing extra is stored.
"""

import secrets
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import STAFF_ROLES, can_manage_class, class_in_scope, get_current_user, in_scope, require_staff
from app.core.database import get_db, iso, utcnow
from app.models.db_models import (
    AssessmentAttemptDB,
    AssignmentDB,
    ClassDB,
    ClassMemberDB,
    CurriculumRecordDB,
    DiagnosticReportDB,
    ModuleCompletionDB,
    UserDB,
)
from app.services.graph import canonical_id, concept_exists, find_chapter

router = APIRouter(tags=["classes"])

KINDS = ("skill_check", "lesson")
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I, which are easy to mix up


class ClassCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    grade_level: int = Field(default=6, ge=1, le=12)
    subject: str = Field(default="Mathematics", min_length=1, max_length=100)
    teacher_id: Optional[str] = Field(default=None, max_length=36)

    @field_validator("name", "subject")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class ClassUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    grade_level: Optional[int] = Field(default=None, ge=1, le=12)
    subject: Optional[str] = Field(default=None, min_length=1, max_length=100)
    teacher_id: Optional[str] = Field(default=None, max_length=36)


class StudentsRequest(BaseModel):
    student_ids: List[str] = Field(min_length=1, max_length=200)


class JoinRequest(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class AssignmentCreate(BaseModel):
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


def _teacher_for(db: Session, actor: UserDB, teacher_id: Optional[str]) -> Optional[str]:
    """Checks a teacher id: an admin may name any staff member in the school; a teacher only themselves."""
    if not teacher_id:
        return None
    if actor.role != "ADMIN" and teacher_id != actor.id:
        raise HTTPException(status_code=403, detail="Only an admin can give a class to another teacher")
    teacher = db.query(UserDB).filter_by(id=teacher_id).first()
    if teacher is None or teacher.role not in STAFF_ROLES or not in_scope(db, actor, teacher_id):
        raise HTTPException(status_code=422, detail="That teacher is not in your school")
    return teacher_id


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


def _target_name(db: Session, a: AssignmentDB) -> str:
    if a.concept_id:
        rec = db.query(CurriculumRecordDB.name).filter_by(id=a.concept_id).first()
        return rec[0] if rec else a.concept_id
    if a.chapter_id:
        ch = find_chapter(db, a.chapter_id)
        return f"Ch {ch.number}: {ch.name}" if ch else a.chapter_id
    return ""


def assignment_status(db: Session, a: AssignmentDB, student_ids: List[str]) -> Dict[str, dict]:
    """
    {student id: {"status": "done" | "started" | "not_started", "done_at"}} for one assignment, from what the
    students actually did. A skill check counts once finished after the assignment was set; a lesson counts when
    completed (even before, since the topic is then already learned).
    """
    out = {sid: {"status": "not_started", "done_at": None} for sid in student_ids}
    if not student_ids:
        return out
    if a.kind == "skill_check":
        q = db.query(AssessmentAttemptDB.user_id, AssessmentAttemptDB.completed_at).filter(
            AssessmentAttemptDB.user_id.in_(student_ids), AssessmentAttemptDB.completed_at >= a.created_at)
        if a.concept_id:
            q = q.filter(AssessmentAttemptDB.selected_concept_id == a.concept_id)
        else:
            q = q.filter(AssessmentAttemptDB.selected_chapter_id == a.chapter_id)
        for sid, when in q:
            row = out[sid]
            if row["done_at"] is None or when < row["done_at"]:
                out[sid] = {"status": "done", "done_at": when}
    else:
        concept = canonical_id(a.concept_id)
        rows = db.query(ModuleCompletionDB).filter(ModuleCompletionDB.user_id.in_(student_ids)).all()
        for m in rows:
            if canonical_id(m.concept_id) != concept:
                continue
            if m.status == "completed":
                out[m.user_id] = {"status": "done", "done_at": m.completed_at or m.updated_at}
            elif out[m.user_id]["status"] != "done" and (m.progress_percent or 0) > 0:
                out[m.user_id] = {"status": "started", "done_at": None}
    return out


def _assignment_view(db: Session, a: AssignmentDB, statuses: Optional[Dict[str, dict]] = None) -> dict:
    view = {
        "id": a.id, "class_id": a.class_id, "title": a.title, "kind": a.kind, "chapter_id": a.chapter_id,
        "concept_id": a.concept_id, "target_name": _target_name(db, a), "note": a.note,
        "due_at": iso(a.due_at), "created_at": iso(a.created_at),
        "overdue": bool(a.due_at and a.due_at < utcnow()),
    }
    if statuses is not None:
        view["done"] = sum(1 for s in statuses.values() if s["status"] == "done")
        view["started"] = sum(1 for s in statuses.values() if s["status"] == "started")
        view["students"] = len(statuses)
    return view


def _class_view(db: Session, klass: ClassDB, user: UserDB, teacher_names: Optional[Dict[str, str]] = None) -> dict:
    teacher_names = teacher_names if teacher_names is not None else _names(db, [klass.teacher_id])
    staff = user.role in STAFF_ROLES
    return {
        "id": klass.id, "name": klass.name, "grade_level": klass.grade_level, "subject": klass.subject,
        "teacher_id": klass.teacher_id, "teacher_name": teacher_names.get(klass.teacher_id),
        "student_count": db.query(ClassMemberDB).filter_by(class_id=klass.id).count(),
        # The join code is for staff to hand out; students don't need to see it again.
        "join_code": klass.join_code if staff else None,
        "can_manage": staff and can_manage_class(user, klass),
        "mine": klass.teacher_id == user.id,
    }


# -------------------------------------------------------------
# Classes
# -------------------------------------------------------------
@router.get("/classes")
def list_classes(user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Staff: the classes of their school (their own first). Students: the classes they are in."""
    if user.role in STAFF_ROLES:
        q = db.query(ClassDB)
        if not (user.role == "ADMIN" and not user.school_id):
            q = q.filter(ClassDB.school_id == user.school_id) if user.school_id else q.filter(ClassDB.school_id.is_(None))
        classes = q.order_by(ClassDB.grade_level, ClassDB.name).all()
    elif user.role == "STUDENT":
        ids = db.query(ClassMemberDB.class_id).filter_by(student_id=user.id)
        classes = db.query(ClassDB).filter(ClassDB.id.in_(ids)).order_by(ClassDB.name).all()
    else:
        classes = []
    names = _names(db, [c.teacher_id for c in classes])
    views = [_class_view(db, c, user, names) for c in classes]
    views.sort(key=lambda v: (not v["mine"],))
    return {"classes": views}


@router.post("/classes", status_code=201)
def create_class(payload: ClassCreate, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    teacher_id = _teacher_for(db, user, payload.teacher_id) or (user.id if user.role == "TEACHER" else None)
    klass = ClassDB(
        name=payload.name, grade_level=payload.grade_level, subject=payload.subject, teacher_id=teacher_id,
        school_id=user.school_id, join_code=_new_code(db),
    )
    db.add(klass)
    db.commit()
    db.refresh(klass)
    return {"message": f"Class {klass.name} created.", "class": _class_view(db, klass, user)}


@router.put("/classes/{class_id}")
def update_class(class_id: str, payload: ClassUpdate, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    if payload.name is not None:
        klass.name = payload.name.strip() or klass.name
    if payload.grade_level is not None:
        klass.grade_level = payload.grade_level
    if payload.subject is not None:
        klass.subject = payload.subject.strip() or klass.subject
    if "teacher_id" in payload.model_fields_set:
        if user.role != "ADMIN":
            raise HTTPException(status_code=403, detail="Only an admin can change a class's teacher")
        klass.teacher_id = _teacher_for(db, user, payload.teacher_id)
    db.commit()
    return {"message": "Class updated.", "class": _class_view(db, klass, user)}


@router.delete("/classes/{class_id}")
def delete_class(class_id: str, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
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
        if klass is None or not db.query(ClassMemberDB).filter_by(class_id=class_id, student_id=user.id).first():
            raise HTTPException(status_code=404, detail="Class not found")
        assignments = db.query(AssignmentDB).filter_by(class_id=class_id).order_by(AssignmentDB.created_at.desc()).all()
        return {"class": _class_view(db, klass, user),
                "assignments": [{**_assignment_view(db, a), **assignment_status(db, a, [user.id])[user.id]} for a in assignments]}
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=404, detail="Class not found")

    klass = class_in_scope(db, user, class_id)
    members = _member_ids(db, class_id)
    users = {u.id: u for u in db.query(UserDB).filter(UserDB.id.in_(members))} if members else {}
    latest: Dict[str, DiagnosticReportDB] = {}
    counts: Dict[str, int] = {}
    if members:
        for r in db.query(DiagnosticReportDB).filter(DiagnosticReportDB.student_id.in_(members)).order_by(
                DiagnosticReportDB.created_at.desc()):
            counts[r.student_id] = counts.get(r.student_id, 0) + 1
            latest.setdefault(r.student_id, r)
    assignments = db.query(AssignmentDB).filter_by(class_id=class_id).order_by(AssignmentDB.created_at.desc()).all()
    statuses = {a.id: assignment_status(db, a, members) for a in assignments}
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
            "assignments_done": sum(1 for a in assignments if statuses[a.id][sid]["status"] == "done"),
        })
    roster.sort(key=lambda r: r["full_name"].lower())
    return {
        "class": _class_view(db, klass, user),
        "students": roster,
        "assignments": [
            {**_assignment_view(db, a, statuses[a.id]),
             "by_student": {sid: s["status"] for sid, s in statuses[a.id].items()}}
            for a in assignments
        ],
    }


@router.post("/classes/{class_id}/students")
def add_students(class_id: str, payload: StudentsRequest, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    _manageable(db, user, class_id)
    current = set(_member_ids(db, class_id))
    added = 0
    for sid in dict.fromkeys(payload.student_ids):
        student = db.query(UserDB).filter_by(id=sid).first()
        if student is None or student.role != "STUDENT" or not in_scope(db, user, sid):
            raise HTTPException(status_code=422, detail="Only students of your school can be added")
        if sid not in current:
            db.add(ClassMemberDB(class_id=class_id, student_id=sid))
            current.add(sid)
            added += 1
    db.commit()
    return {"message": f"{added} student{'' if added == 1 else 's'} added.", "added": added}


@router.get("/classes/{class_id}/candidates")
def class_candidates(class_id: str, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    """Students of the school who are not in this class yet, for the 'add students' picker."""
    klass = class_in_scope(db, user, class_id)
    members = set(_member_ids(db, class_id))
    q = db.query(UserDB).filter(UserDB.role == "STUDENT")
    q = q.filter(UserDB.school_id == klass.school_id) if klass.school_id else q.filter(UserDB.school_id.is_(None))
    return {"students": [
        {"id": u.id, "full_name": u.full_name, "email": u.email, "grade_level": u.grade_level, "section": u.section}
        for u in q.order_by(UserDB.full_name).all() if u.id not in members
    ]}


@router.delete("/classes/{class_id}/students/{student_id}")
def remove_student(class_id: str, student_id: str, user: UserDB = Depends(require_staff), db: Session = Depends(get_db)):
    _manageable(db, user, class_id)
    n = db.query(ClassMemberDB).filter_by(class_id=class_id, student_id=student_id).delete(synchronize_session=False)
    db.commit()
    if not n:
        raise HTTPException(status_code=404, detail="That student is not in this class")
    return {"message": "Student removed from the class."}


@router.post("/classes/join")
def join_class(payload: JoinRequest, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """A student joins a class of their own school with the code their teacher gave them."""
    if user.role != "STUDENT":
        raise HTTPException(status_code=403, detail="Only students join classes with a code")
    klass = db.query(ClassDB).filter_by(join_code=payload.code.strip().upper()).first()
    # Same message for a wrong code and another school's code, so codes can't be probed across schools.
    if klass is None or klass.school_id != user.school_id:
        raise HTTPException(status_code=404, detail="No class with that code. Check it with your teacher.")
    if not db.query(ClassMemberDB).filter_by(class_id=klass.id, student_id=user.id).first():
        db.add(ClassMemberDB(class_id=klass.id, student_id=user.id))
        db.commit()
    return {"message": f"You joined {klass.name}.", "class": _class_view(db, klass, user)}


# -------------------------------------------------------------
# Assignments
# -------------------------------------------------------------
@router.post("/classes/{class_id}/assignments", status_code=201)
def create_assignment(class_id: str, payload: AssignmentCreate, user: UserDB = Depends(require_staff),
                      db: Session = Depends(get_db)):
    klass = _manageable(db, user, class_id)
    concept_id = canonical_id(payload.concept_id) if payload.concept_id else None
    chapter_id = payload.chapter_id
    if payload.kind == "lesson" and not concept_id:
        raise HTTPException(status_code=422, detail="Pick the topic for the lesson")
    if payload.kind == "skill_check" and not (concept_id or chapter_id):
        raise HTTPException(status_code=422, detail="Pick a chapter or a topic for the skill check")
    if concept_id and not concept_exists(db, concept_id):
        raise HTTPException(status_code=422, detail="Unknown topic")
    if chapter_id:
        chapter = find_chapter(db, chapter_id)
        if chapter is None:
            raise HTTPException(status_code=422, detail="Unknown chapter")
        chapter_id = chapter.id
    if concept_id and not chapter_id:
        rec = db.query(CurriculumRecordDB.chapter_id).filter_by(id=concept_id).first()
        chapter_id = rec[0] if rec else None
    due = _naive_utc(payload.due_at)
    if due and due < utcnow() - timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="The due date is in the past")
    a = AssignmentDB(class_id=klass.id, created_by=user.id, kind=payload.kind, chapter_id=chapter_id,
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
    classes = {c.id: c for c in db.query(ClassDB).filter(ClassDB.id.in_(class_ids))}
    out = []
    for a in db.query(AssignmentDB).filter(AssignmentDB.class_id.in_(class_ids)):
        status = assignment_status(db, a, [user.id])[user.id]
        out.append({**_assignment_view(db, a), "class_name": classes[a.class_id].name,
                    "grade_level": classes[a.class_id].grade_level, "status": status["status"],
                    "done_at": iso(status["done_at"])})
    far = "9999"
    out.sort(key=lambda v: (v["status"] == "done", v["due_at"] or far, v["created_at"] or ""))
    return {"assignments": out}
