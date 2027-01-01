"""
Family codes: a student (or their teacher) hands the code to a parent, who uses it to sign up or to add the child
to an existing parent account. See app/services/family.py.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import STAFF_ROLES, get_current_user, in_scope
from app.core.database import get_db
from app.models.db_models import ParentStudentLinkDB, UserDB
from app.services import family

router = APIRouter(tags=["family codes"])


class CodeRequest(BaseModel):
    code: str = Field(min_length=4, max_length=20)


def wrong_code(limit_key: str) -> HTTPException:
    family.wrong_code_limiter.hit(limit_key)
    return HTTPException(status_code=404, detail="That family code is not right. Check it with your child or their teacher.")


def check_limit(limit_key: str) -> None:
    if family.wrong_code_limiter.is_limited(limit_key):
        raise HTTPException(status_code=429, detail="Too many wrong codes. Please try again in an hour.",
                            headers={"Retry-After": str(max(family.wrong_code_limiter.retry_after(limit_key), 1))})


def _student_you_can_see(db: Session, user: UserDB, student_id: str) -> UserDB:
    """The student's own account, or a student in a staff member's school. Parents never see codes."""
    allowed = user.id == student_id or (user.role in STAFF_ROLES and in_scope(db, user, student_id))
    student = db.get(UserDB, student_id) if allowed else None
    if student is None or student.role != "STUDENT":
        raise HTTPException(status_code=404, detail="Student not found")
    return student


def _code_view(db: Session, student: UserDB) -> dict:
    code = family.ensure_code(db, student.id)
    db.commit()
    parents = db.query(UserDB).join(ParentStudentLinkDB, ParentStudentLinkDB.parent_id == UserDB.id).filter(
        ParentStudentLinkDB.student_id == student.id).order_by(UserDB.full_name).all()
    return {"student_id": student.id, "student_name": student.full_name, "code": family.pretty(code),
            "parents": [{"id": p.id, "full_name": p.full_name} for p in parents],
            "can_add_more": len(parents) < family.MAX_PARENTS}


@router.get("/family/code/{student_id}")
def get_family_code(student_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    return _code_view(db, _student_you_can_see(db, user, student_id))


@router.post("/family/code/{student_id}/reset")
def reset_family_code(student_id: str, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """A new code (for example if the old one was shared by mistake). Parents already linked stay linked."""
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Ask your teacher to make a new family code")
    student = _student_you_can_see(db, user, student_id)
    family.replace_code(db, student.id)
    db.commit()
    return _code_view(db, student)


@router.post("/family/check")
def check_family_code(payload: CodeRequest, request: Request, db: Session = Depends(get_db)):
    """For the parent sign-up page: whose code this is, as 'Aarav S.', so the parent knows it is the right child."""
    from app.api.auth import client_ip

    key = f"ip|{client_ip(request)}"
    check_limit(key)
    student = family.student_for_code(db, payload.code)
    if student is None or not student.active or (student.school and not student.school.active):
        raise wrong_code(key)
    if family.parent_count(db, student.id) >= family.MAX_PARENTS:
        raise HTTPException(status_code=409, detail="This child already has the most parent accounts allowed. Ask the school for help.")
    return {"student_name": family.short_name(student)}


@router.post("/parent/link-child", status_code=201)
def link_child(payload: CodeRequest, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """An existing parent account adds another child with that child's family code."""
    if user.role != "PARENT":
        raise HTTPException(status_code=403, detail="Only parent accounts can add a child")
    key = f"user|{user.id}"
    check_limit(key)
    student = family.student_for_code(db, payload.code)
    if student is None or student.school_id != user.school_id or not student.active:
        raise wrong_code(key)
    if db.query(ParentStudentLinkDB).filter_by(parent_id=user.id, student_id=student.id).first():
        return {"message": f"{student.full_name} is already linked to your account.", "student_id": student.id}
    if family.parent_count(db, student.id) >= family.MAX_PARENTS:
        raise HTTPException(status_code=409, detail="This child already has the most parent accounts allowed. Ask the school for help.")
    family.link(db, user, student)
    db.commit()
    return {"message": f"{student.full_name} has been added to your account.", "student_id": student.id}
