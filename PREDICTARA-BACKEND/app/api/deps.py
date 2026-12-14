from typing import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token, password_version
from app.models.db_models import ParentStudentLinkDB, UserDB

bearer_scheme = HTTPBearer(auto_error=False)

STAFF_ROLES = ("TEACHER", "ADMIN")


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> UserDB:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    payload = decode_access_token(credentials.credentials)
    if not payload or not payload.get("sub"):
        raise unauthorized
    user = db.query(UserDB).filter_by(id=payload["sub"]).first()
    if user is None or payload.get("pwv") != password_version(user.password_hash):
        # Unknown user, or the password changed after this token was issued.
        raise unauthorized
    return user


def require_roles(*roles: str) -> Callable[..., UserDB]:
    def dependency(user: UserDB = Depends(get_current_user)) -> UserDB:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user

    return dependency


require_staff = require_roles(*STAFF_ROLES)
require_admin = require_roles("ADMIN")


def school_user_ids(db: Session, user: UserDB):
    """
    Subquery of user ids in the caller's school, or None if the caller is not tied to a school
    (unscoped staff see every school).
    """
    if not user.school_id:
        return None
    return db.query(UserDB.id).filter(UserDB.school_id == user.school_id)


def student_ids_in_scope(db: Session, user: UserDB):
    """
    Subquery of the STUDENT accounts a staff member's class views cover. Staff who try a diagnostic
    themselves are not students, so their trial runs never show up in class analytics or the review queue.
    """
    q = db.query(UserDB.id).filter(UserDB.role == "STUDENT")
    if user.school_id:
        q = q.filter(UserDB.school_id == user.school_id)
    return q


def in_scope(db: Session, viewer: UserDB, target_user_id: str) -> bool:
    """Whether a staff member may act on this user (same school, or viewer is unscoped)."""
    if not viewer.school_id:
        return True
    target = db.query(UserDB.school_id).filter(UserDB.id == target_user_id).first()
    return target is not None and target[0] == viewer.school_id


def can_view_student(db: Session, user: UserDB, student_id: str) -> bool:
    if user.id == student_id:
        return True
    if user.role in STAFF_ROLES:
        return in_scope(db, user, student_id)
    if user.role == "PARENT":
        return (
            db.query(ParentStudentLinkDB)
            .filter_by(parent_id=user.id, student_id=student_id)
            .first()
            is not None
        )
    return False


def ensure_can_view_student(db: Session, user: UserDB, student_id: str) -> None:
    if not can_view_student(db, user, student_id):
        # 404 rather than 403 so the endpoint does not reveal which students exist.
        raise HTTPException(status_code=404, detail="Not found")
