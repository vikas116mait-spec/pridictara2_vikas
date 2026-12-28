"""
Parent messages: one conversation per student between the student's parents and school staff.

Assigned teachers and school admins can write to the parents, send a progress update, or message a whole class at once.
Parents can reply. Students do not see these conversations. Every message stays in the app; WhatsApp delivery to
parents who opted in is coded but on hold (see app/services/notify.py).
"""

from datetime import timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.classes import assignment_statuses
from app.api.deps import (
    STAFF_ROLES,
    activity_visible,
    class_in_scope,
    get_current_user,
    in_scope,
    report_visible,
    student_ids_in_scope,
    teacher_classes,
)
from app.core.database import get_db, iso, utcnow
from app.models.db_models import (
    AssignmentDB,
    ClassDB,
    ClassMemberDB,
    ContactChannelDB,
    DiagnosticReportDB,
    MessageDB,
    MessageReadDB,
    ModuleCompletionDB,
    ParentStudentLinkDB,
    PracticeAttemptDB,
    UserDB,
)
from app.services import notify

router = APIRouter(tags=["messages"])

# Only reports a parent may already see go into a progress update.
PARENT_VISIBLE = ("APPROVED", "AUTO_DISPATCHED")


class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank")
        return v


class ProgressRequest(BaseModel):
    student_id: Optional[str] = Field(default=None, max_length=36)
    class_id: Optional[str] = Field(default=None, max_length=36)


class ContactUpdate(BaseModel):
    whatsapp_number: Optional[str] = Field(default=None, max_length=20)
    whatsapp_opt_in: bool = False


# -------------------------------------------------------------
# Access
# -------------------------------------------------------------
def _is_parent_of(db: Session, user: UserDB, student_id: str) -> bool:
    return user.role == "PARENT" and db.query(ParentStudentLinkDB).filter_by(
        parent_id=user.id, student_id=student_id).first() is not None


def _thread_student(db: Session, user: UserDB, student_id: str) -> UserDB:
    """The student whose conversation this is, if the user may read and write it (their parent, or school staff)."""
    student = db.query(UserDB).filter_by(id=student_id).first()
    allowed = student is not None and student.role == "STUDENT" and (
        _is_parent_of(db, user, student_id) or (user.role in STAFF_ROLES and in_scope(db, user, student_id)))
    if not allowed:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return student


def _view(m: MessageDB, me: UserDB) -> dict:
    return {
        "id": m.id, "student_id": m.student_id, "sender_name": m.sender_name, "sender_role": m.sender_role,
        "kind": m.kind, "body": m.body, "created_at": iso(m.created_at), "mine": m.sender_id == me.id,
        "delivery": m.delivery or {},
    }


def _visible_messages(user):
    # Parents write to the school. Each teacher sees their own replies and progress notes.
    if user.role == "TEACHER":
        return (MessageDB.sender_id == user.id) | (MessageDB.sender_role == "PARENT")
    return True


def _unread(db: Session, user: UserDB, student_ids: List[str]) -> Dict[str, int]:
    if not student_ids:
        return {}
    reads = {r.student_id: r.last_read_at for r in db.query(MessageReadDB).filter(
        MessageReadDB.user_id == user.id, MessageReadDB.student_id.in_(student_ids))}
    out = {sid: 0 for sid in student_ids}
    rows = db.query(MessageDB.student_id, MessageDB.created_at, MessageDB.sender_id).filter(
        MessageDB.student_id.in_(student_ids), _visible_messages(user))
    for sid, when, sender in rows:
        if sender != user.id and (sid not in reads or when > reads[sid]):
            out[sid] += 1
    return out


def _mark_read(db: Session, user: UserDB, student_id: str) -> None:
    row = db.query(MessageReadDB).filter_by(user_id=user.id, student_id=student_id).first()
    if row is None:
        db.add(MessageReadDB(user_id=user.id, student_id=student_id, last_read_at=utcnow()))
    else:
        row.last_read_at = utcnow()


def _post(db: Session, sender: UserDB, student_id: str, body: str, kind: str) -> MessageDB:
    m = MessageDB(student_id=student_id, sender_id=sender.id, sender_name=sender.full_name, sender_role=sender.role,
                  kind=kind, body=body)
    m.delivery = notify.delivery_plan(db, m)
    db.add(m)
    return m


def _send_later(background: BackgroundTasks, db: Session, messages: List[MessageDB]) -> None:
    queued = [m for m in messages if isinstance((m.delivery or {}).get("whatsapp"), dict) and m.delivery["whatsapp"]]
    if queued:
        names = {u.id: u.full_name for u in db.query(UserDB).filter(UserDB.id.in_({m.student_id for m in queued}))}
        background.add_task(notify.deliver, [m.id for m in queued], names)


# -------------------------------------------------------------
# Progress update text
# -------------------------------------------------------------
def progress_text(db: Session, student: UserDB, user: UserDB, klass: Optional[ClassDB] = None) -> str:
    """A short, plain progress update built from what the parent may see. No AI, so it is instant and free."""
    first = student.full_name.split(" ")[0]
    week_ago = utcnow() - timedelta(days=7)
    practised = db.query(func.count(PracticeAttemptDB.id)).filter(
        activity_visible(db, user, PracticeAttemptDB.user_id, PracticeAttemptDB.concept_id, klass),
        PracticeAttemptDB.user_id == student.id, PracticeAttemptDB.created_at >= week_ago).scalar() or 0
    lessons = db.query(func.count(ModuleCompletionDB.id)).filter(
        activity_visible(db, user, ModuleCompletionDB.user_id, ModuleCompletionDB.concept_id, klass),
        ModuleCompletionDB.user_id == student.id, ModuleCompletionDB.status == "completed",
        ModuleCompletionDB.completed_at >= week_ago).scalar() or 0
    parts = []
    if practised or lessons:
        bits = []
        if practised:
            bits.append(f"answered {practised} practice question{'' if practised == 1 else 's'}")
        if lessons:
            bits.append(f"finished {lessons} lesson{'' if lessons == 1 else 's'}")
        parts.append(f"This week {first} {' and '.join(bits)}.")
    else:
        parts.append(f"{first} did not practise on Predictara this week.")

    reports = db.query(DiagnosticReportDB).filter(
        report_visible(db, user), DiagnosticReportDB.student_id == student.id, DiagnosticReportDB.moderator_status.in_(PARENT_VISIBLE),
    )
    if klass:
        reports = reports.filter_by(grade_level=klass.grade_level, subject=klass.subject)
        parts.insert(0, f"{klass.name} · {klass.subject}")
    rep = reports.order_by(DiagnosticReportDB.created_at.desc()).first()
    if rep:
        acc = (rep.evidence_summary or {}).get("accuracy")
        matrix = [d for d in (rep.diagnoses_matrix or []) if isinstance(d, dict)]
        strong = [d.get("concept_name") for d in matrix if d.get("status") == "mastered" and d.get("concept_name")]
        weak = [d.get("concept_name") for d in matrix if d.get("status") in ("weak", "developing") and d.get("concept_name")]
        line = f"Latest skill check ({rep.created_at:%d %b})"
        line += f": {round(acc * 100)}% correct." if isinstance(acc, (int, float)) else "."
        parts.append(line)
        if strong:
            parts.append(f"Doing well in: {', '.join(strong[:3])}.")
        if weak:
            parts.append(f"Needs practice in: {', '.join(weak[:3])}.")

    memberships = db.query(ClassMemberDB.class_id).filter_by(student_id=student.id)
    if klass:
        memberships = memberships.filter_by(class_id=klass.id)
    elif user.role == "TEACHER":
        memberships = memberships.filter(ClassMemberDB.class_id.in_(teacher_classes(db, user).with_entities(ClassDB.id)))
    class_ids = [c for (c,) in memberships]
    if class_ids:
        assignments = db.query(AssignmentDB).filter(AssignmentDB.class_id.in_(class_ids)).all()
        statuses = assignment_statuses(db, assignments, [student.id])
        pending = [a for a in assignments if student.id in statuses[a.id] and statuses[a.id][student.id]["status"] != "done"]
        if pending:
            pending.sort(key=lambda a: a.due_at or utcnow() + timedelta(days=3650))
            a = pending[0]
            due = f", due {a.due_at:%d %b}" if a.due_at else ""
            more = f" (and {len(pending) - 1} more)" if len(pending) > 1 else ""
            parts.append(f"Still to do: {a.title}{due}{more}.")
    parts.append("A few minutes of practice each day helps a lot.")
    return " ".join(parts)


# -------------------------------------------------------------
# Endpoints
# -------------------------------------------------------------
@router.get("/messages/threads")
def list_threads(user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Parents: one conversation per linked child. Staff: conversations with messages in their school, newest first."""
    if user.role == "PARENT":
        ids = [s for (s,) in db.query(ParentStudentLinkDB.student_id).filter_by(parent_id=user.id)]
    elif user.role in STAFF_ROLES:
        scope = student_ids_in_scope(db, user)
        ids = list({s for (s,) in db.query(MessageDB.student_id).filter(MessageDB.student_id.in_(scope), _visible_messages(user))})
    else:
        return {"threads": [], "unread_total": 0}
    if not ids:
        return {"threads": [], "unread_total": 0}
    names = {u.id: u.full_name for u in db.query(UserDB).filter(UserDB.id.in_(ids))}
    unread = _unread(db, user, ids)
    last: Dict[str, MessageDB] = {}
    for m in db.query(MessageDB).filter(MessageDB.student_id.in_(ids), _visible_messages(user)).order_by(MessageDB.created_at.desc()):
        last.setdefault(m.student_id, m)
    threads = [{
        "student_id": sid, "student_name": names.get(sid, "Student"), "unread": unread.get(sid, 0),
        "last": _view(last[sid], user) if sid in last else None,
    } for sid in ids]
    threads.sort(key=lambda t: (t["last"] or {}).get("created_at") or "", reverse=True)
    return {"threads": threads, "unread_total": sum(unread.values())}


@router.get("/messages/unread")
def unread_count(user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "PARENT":
        ids = [s for (s,) in db.query(ParentStudentLinkDB.student_id).filter_by(parent_id=user.id)]
    elif user.role in STAFF_ROLES:
        scope = student_ids_in_scope(db, user)
        ids = list({s for (s,) in db.query(MessageDB.student_id).filter(MessageDB.student_id.in_(scope), _visible_messages(user))})
    else:
        ids = []
    return {"unread": sum(_unread(db, user, ids).values())}


@router.get("/messages/thread/{student_id}")
def read_thread(student_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    student = _thread_student(db, user, student_id)
    messages = db.query(MessageDB).filter_by(student_id=student_id).filter(_visible_messages(user)).order_by(MessageDB.created_at).all()
    # Built before the commit: committing expires every loaded row, and reading one afterwards fetches it again.
    body = {"student_id": student_id, "student_name": student.full_name,
            "has_parent": db.query(ParentStudentLinkDB.id).filter_by(student_id=student_id).first() is not None,
            "messages": [_view(m, user) for m in messages]}
    _mark_read(db, user, student_id)
    db.commit()
    return body


@router.post("/messages/thread/{student_id}", status_code=201)
def write_message(student_id: str, payload: MessageCreate, background: BackgroundTasks,
                  user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    _thread_student(db, user, student_id)
    m = _post(db, user, student_id, payload.body, "reply" if user.role == "PARENT" else "note")
    _mark_read(db, user, student_id)
    db.commit()
    db.refresh(m)
    _send_later(background, db, [m])
    return {"message": _view(m, user)}


@router.post("/messages/class/{class_id}", status_code=201)
def message_class(class_id: str, payload: MessageCreate, background: BackgroundTasks,
                  user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """The same note to the parents of every student in a class (one message in each student's conversation)."""
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    klass = class_in_scope(db, user, class_id)
    ids = [s for (s,) in student_ids_in_scope(db, user, klass.id)]
    if not ids:
        raise HTTPException(status_code=409, detail="This class has no students yet")
    sent = [_post(db, user, sid, payload.body, "note") for sid in ids]
    db.commit()
    _send_later(background, db, sent)
    with_parents = db.query(func.count(func.distinct(ParentStudentLinkDB.student_id))).filter(
        ParentStudentLinkDB.student_id.in_(ids)).scalar() or 0
    return {"message": f"Sent to the parents of {len(ids)} student{'' if len(ids) == 1 else 's'}"
                       f" ({with_parents} with a parent account linked).", "sent": len(ids)}


@router.post("/messages/progress", status_code=201)
def send_progress(payload: ProgressRequest, background: BackgroundTasks,
                  user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Sends each student's parents a progress update written from their latest results (one student or a class)."""
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    klass = None
    if payload.class_id:
        klass = class_in_scope(db, user, payload.class_id)
        ids = [s for (s,) in student_ids_in_scope(db, user, klass.id)]
    elif payload.student_id:
        _thread_student(db, user, payload.student_id)
        ids = [payload.student_id]
    else:
        raise HTTPException(status_code=422, detail="Choose a student or a class")
    if not ids:
        raise HTTPException(status_code=409, detail="This class has no students yet")
    students = db.query(UserDB).filter(UserDB.id.in_(ids)).all()
    sent = [_post(db, user, s.id, progress_text(db, s, user, klass), "progress") for s in students]
    db.commit()
    _send_later(background, db, sent)
    return {"message": f"Progress update sent for {len(sent)} student{'' if len(sent) == 1 else 's'}.",
            "sent": len(sent), "preview": sent[0].body if len(sent) == 1 else None}


@router.get("/messages/contact")
def get_contact(user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.query(ContactChannelDB).filter_by(user_id=user.id).first()
    return {"whatsapp_number": row.whatsapp_number if row else None,
            "whatsapp_opt_in": bool(row and row.whatsapp_opt_in),
            "whatsapp_live": notify.whatsapp.enabled()}


@router.put("/messages/contact")
def set_contact(payload: ContactUpdate, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """A parent's WhatsApp number and consent to receive updates there."""
    if user.role != "PARENT":
        raise HTTPException(status_code=403, detail="Only parents set up WhatsApp updates")
    number = notify.normalise_phone(payload.whatsapp_number) if payload.whatsapp_number else None
    if payload.whatsapp_number and not number:
        raise HTTPException(status_code=422, detail="Enter a mobile number, for example 98765 43210 or +91 98765 43210")
    if payload.whatsapp_opt_in and not number:
        raise HTTPException(status_code=422, detail="Add a mobile number to get WhatsApp updates")
    row = db.query(ContactChannelDB).filter_by(user_id=user.id).first()
    if row is None:
        row = ContactChannelDB(user_id=user.id)
        db.add(row)
    row.whatsapp_number, row.whatsapp_opt_in, row.updated_at = number, payload.whatsapp_opt_in, utcnow()
    db.commit()
    return {"message": "Saved.", "whatsapp_number": number, "whatsapp_opt_in": row.whatsapp_opt_in,
            "whatsapp_live": notify.whatsapp.enabled()}
