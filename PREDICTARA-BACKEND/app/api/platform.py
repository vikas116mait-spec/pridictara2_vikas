"""Platform-only operations. Every management action names a school explicitly."""
import secrets
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_owner
from app.core.database import get_db, iso
from app.core.security import hash_password
from app.models.db_models import ClassDB, DiagnosticReportDB, PlatformEventDB, SchoolDB, UserDB
from app.models.schemas import AdminUserCreateRequest, PasswordResetRequest

router = APIRouter(prefix="/platform", tags=["platform"], dependencies=[Depends(require_owner)])


class SchoolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=255)


class SchoolEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(None, min_length=2, max_length=255)
    active: bool | None = None


class AccountState(BaseModel):
    active: bool


class AdminInput(AdminUserCreateRequest):
    role: str = "ADMIN"

    @field_validator("role")
    @classmethod
    def only_admin(cls, value):
        if value != "ADMIN":
            raise ValueError("Only a school administrator can be appointed here.")
        return value


def audit(db, actor, action, school_id, target):
    db.add(PlatformEventDB(actor_id=actor.id, school_id=school_id, action=action, target_id=target))


def school_by_id(db, school_id):
    school = db.get(SchoolDB, school_id)
    if school is None:
        raise HTTPException(404, "School not found")
    return school


def school_view(s):
    return {"id": s.id, "name": s.name, "code": s.code, "active": s.active}


def admin_view(admin):
    return {"id": admin.id, "school_id": admin.school_id, "name": admin.full_name, "email": admin.email, "active": admin.active}


@router.get("/schools")
def schools(db: Session = Depends(get_db)):
    counts = defaultdict(Counter)
    admins = defaultdict(list)
    for sid, role, count in db.query(UserDB.school_id, UserDB.role, func.count()).group_by(UserDB.school_id, UserDB.role):
        counts[sid][role] = count
    for row in db.query(UserDB).filter_by(role="ADMIN").order_by(UserDB.full_name):
        admins[row.school_id].append(admin_view(row))
    classes = dict(db.query(ClassDB.school_id, func.count()).group_by(ClassDB.school_id))
    totals = defaultdict(Counter)
    bloom = defaultdict(lambda: defaultdict(Counter))
    rows = db.query(UserDB.school_id, DiagnosticReportDB.evidence_summary, DiagnosticReportDB.creative_task).join(
        DiagnosticReportDB, UserDB.id == DiagnosticReportDB.student_id
    ).filter(UserDB.role == "STUDENT", UserDB.school_id.isnot(None))
    for sid, summary, task in rows.yield_per(200):
        if task and "score" in task:
            bloom[sid]["create"]["right"] += task["score"]
            bloom[sid]["create"]["total"] += 3
        totals[sid]["reports"] += 1
        summary = summary or {}
        if summary.get("total_questions") and summary.get("correct_answers") is not None:
            totals[sid]["total"] += summary["total_questions"]
            totals[sid]["right"] += summary["correct_answers"]
        for item in summary.get("bloom_confirmed") or []:
            b = bloom[sid][item["key"]]
            b["total"] += item["total"]
            b["right"] += item["right"]
    result = []
    for s in db.query(SchoolDB).order_by(SchoolDB.name):
        sid = s.id
        result.append({**school_view(s), "admins": admins[sid], "teachers": counts[sid]["TEACHER"],
                       "students": counts[sid]["STUDENT"], "classes": classes.get(sid, 0),
                       "reports": totals[sid]["reports"], "answers": totals[sid]["total"],
                       "right": totals[sid]["right"], "bloom": dict(bloom[sid])})
    return {"schools": result, "unassigned_admins": admins[None]}


@router.post("/schools", status_code=201)
def create_school(body: SchoolInput, user=Depends(require_owner), db: Session = Depends(get_db)):
    school = SchoolDB(name=body.name, code=secrets.token_hex(5).upper())
    db.add(school)
    db.flush()
    audit(db, user, "School created", school.id, school.id)
    db.commit()
    return school_view(school)


@router.patch("/schools/{school_id}")
def edit_school(school_id: str, body: SchoolEdit, user=Depends(require_owner), db: Session = Depends(get_db)):
    school = school_by_id(db, school_id)
    if body.name and body.name != school.name:
        school.name = body.name
        audit(db, user, "School renamed", school.id, school.id)
    if body.active is not None and body.active != school.active:
        school.active = body.active
        school.auth_epoch += 1
        audit(db, user, "School activated" if body.active else "School suspended", school.id, school.id)
    db.commit()
    return school_view(school)


@router.get("/schools/{school_id}/directory")
def directory(school_id: str, user=Depends(require_owner), db: Session = Depends(get_db)):
    school_by_id(db, school_id)
    members = db.query(UserDB).filter_by(school_id=school_id).order_by(UserDB.full_name)
    data = [{"id": r.id, "name": r.full_name, "role": r.role, "grade": r.grade_level} for r in members]
    audit(db, user, "School directory opened", school_id, school_id)
    db.commit()
    return data


@router.post("/schools/{school_id}/admins", status_code=201)
def add_admin(school_id: str, body: AdminInput, user=Depends(require_owner), db: Session = Depends(get_db)):
    school_by_id(db, school_id)
    email = body.email.strip().lower()
    if db.query(UserDB.id).filter_by(email=email).first():
        raise HTTPException(409, "This address is already registered. Use a dedicated school admin email.")
    admin = UserDB(role="ADMIN", school_id=school_id, email=email, full_name=body.full_name,
                   password_hash=hash_password(body.password))
    db.add(admin)
    db.flush()
    audit(db, user, "School admin appointed", school_id, admin.id)
    db.commit()
    return admin_view(admin)


def account(db, school_id, uid):
    result = db.query(UserDB).filter_by(school_id=school_id, role="ADMIN", id=uid).first()
    if not result:
        raise HTTPException(404, "School admin not found")
    return result


@router.patch("/schools/{school_id}/admins/{uid}")
def change_access(school_id: str, uid: str, body: AccountState, user=Depends(require_owner), db: Session = Depends(get_db)):
    admin = account(db, school_id, uid)
    if body.active != admin.active:
        admin.active = body.active
        admin.auth_epoch += 1
        audit(db, user, "Admin enabled" if body.active else "Admin suspended", school_id, uid)
        db.commit()
    return admin_view(admin)


@router.post("/schools/{school_id}/admins/{uid}/reset")
def reset(school_id: str, uid: str, body: PasswordResetRequest, user=Depends(require_owner), db: Session = Depends(get_db)):
    admin = account(db, school_id, uid)
    admin.password_hash = hash_password(body.new_password)
    audit(db, user, "Admin password reset", school_id, uid)
    db.commit()
    return admin_view(admin)


@router.post("/schools/{school_id}/assign/{uid}")
def assign_legacy(school_id: str, uid: str, user=Depends(require_owner), db: Session = Depends(get_db)):
    school_by_id(db, school_id)
    updated = db.query(UserDB).filter_by(id=uid, role="ADMIN", school_id=None).update(
        {UserDB.school_id: school_id, UserDB.auth_epoch: UserDB.auth_epoch + 1})
    if not updated:
        raise HTTPException(409, "Only unassigned school admins can be assigned.")
    audit(db, user, "Legacy admin assigned", school_id, uid)
    db.commit()
    return {"assigned": True}


@router.get("/events")
def events(db: Session = Depends(get_db)):
    rows = db.query(PlatformEventDB, UserDB.full_name, SchoolDB.name).outerjoin(
        UserDB, UserDB.id == PlatformEventDB.actor_id).outerjoin(
        SchoolDB, SchoolDB.id == PlatformEventDB.school_id).order_by(PlatformEventDB.created_at.desc()).limit(100)
    return [{"id": e.id, "action": e.action, "actor": actor or e.actor_id, "school": name,
             "target": e.target_id, "at": iso(e.created_at)} for e, actor, name in rows]
