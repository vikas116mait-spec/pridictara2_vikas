from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, case, literal, tuple_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token, password_version
from app.models.db_models import (
    ClassDB,
    ClassMemberDB,
    CurriculumRecordDB,
    DiagnosticReportDB,
    ParentStudentLinkDB,
    UserDB,
)
from app.services.graph import SEED_ALIASES, canonical_id
from app.services.school_scope import scope_session

bearer_scheme = HTTPBearer(auto_error=False)

STAFF_ROLES = ("TEACHER", "ADMIN")
LANGUAGES = ("en", "hi")


def request_language(request: Request) -> str:
    """The language the student chose in the app ('hi' or 'en'), sent by the frontend as X-Language."""
    lang = (request.headers.get("x-language") or "").strip().lower()[:2]
    return lang if lang in LANGUAGES else "en"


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
    if (payload.get("role") != user.role or payload.get("epoch", 0) != user.auth_epoch
            or payload.get("school_epoch", 0) != (user.school.auth_epoch if user.school else 0)):
        raise unauthorized
    check_access(user)
    scope_session(db, user)
    return user


def check_access(user):
    if (not user.active or (user.school_id and (not user.school or not user.school.active))
            or (user.role == "SUPER_ADMIN" and user.school_id)
            or (user.role == "ADMIN" and not user.school_id)):
        raise HTTPException(403, "Account or school inactive or unassigned. Contact the platform owner.")


def require_roles(*roles: str) -> Callable[..., UserDB]:
    def dependency(user: UserDB = Depends(get_current_user)) -> UserDB:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user

    return dependency


require_staff = require_roles(*STAFF_ROLES)
require_admin = require_roles("ADMIN")
require_owner = require_roles("SUPER_ADMIN")
require_editor = require_roles(*STAFF_ROLES, "SUPER_ADMIN")


def _is_platform_admin(user: UserDB) -> bool:
    return user.role == "SUPER_ADMIN" and not user.school_id


def school_user_ids(db: Session, user: UserDB):
    """
    Subquery of user ids in the caller's school, or None for a platform admin (who sees every school).
    Other staff without a school see only accounts that have no school either, never another school's.
    """
    if _is_platform_admin(user):
        return None
    if not user.school_id:
        return db.query(UserDB.id).filter(UserDB.school_id.is_(None))
    return db.query(UserDB.id).filter(UserDB.school_id == user.school_id)


def teacher_classes(db: Session, user: UserDB):
    return db.query(ClassDB).filter(
        ClassDB.teacher_id == user.id, ClassDB.school_id == user.school_id)


def _enrolments(db, user):
    """Keep student, grade and subject together even when no class filter was selected."""
    return db.query(ClassMemberDB.student_id, ClassDB.grade_level, ClassDB.subject).join(
        ClassDB, ClassDB.id == ClassMemberDB.class_id
    ).filter(ClassDB.id.in_(teacher_classes(db, user).with_entities(ClassDB.id)))


def report_visible(db, viewer):
    """Additional subject boundary after checking the student's identity or school."""
    if viewer.role != "TEACHER":
        return True
    r = DiagnosticReportDB
    return (r.student_id == viewer.id) | tuple_(r.student_id, r.grade_level, r.subject).in_(_enrolments(db, viewer))


def activity_visible(db, viewer, student, topic, klass=None):
    """Filter individual learning records through the student's actual subject enrolments."""
    c = CurriculumRecordDB
    canonical = case(SEED_ALIASES, value=topic, else_=topic)
    if klass is not None:
        return canonical.in_(db.query(c.id).filter_by(
            class_level=klass.grade_level, subject=klass.subject, record_type="concept").correlate(None))
    if viewer.role != "TEACHER":
        return True
    topics = _enrolments(db, viewer).join(c, and_(
        c.class_level == ClassDB.grade_level, c.subject == ClassDB.subject, c.record_type == "concept",
    )).with_entities(ClassMemberDB.student_id, c.id).correlate(None)
    return (student == viewer.id) | tuple_(student, canonical).in_(topics)


def ensure_teaches_topic(db, viewer, sid, concept_id):
    if viewer.role == "TEACHER" and not db.query(CurriculumRecordDB.id).filter(
        CurriculumRecordDB.id == canonical_id(concept_id),
        activity_visible(db, viewer, literal(sid), CurriculumRecordDB.id),
    ).first():
        raise HTTPException(404, "Topic not found for this student")


def student_ids_in_scope(db: Session, user: UserDB, class_id: Optional[str] = None):
    """
    Subquery of the STUDENT accounts a staff member's class views cover. Staff who try a diagnostic
    themselves are not students, so their trial runs never show up in class analytics or the review queue.
    With class_id, only that class's students (404 if the class is not in the staff member's school).
    """
    q = db.query(UserDB.id).filter(UserDB.role == "STUDENT")
    if user.role == "TEACHER":
        q = q.filter(UserDB.id.in_(_enrolments(db, user).with_entities(ClassMemberDB.student_id)))
    if class_id:
        class_in_scope(db, user, class_id)
        q = q.filter(UserDB.id.in_(db.query(ClassMemberDB.student_id).filter(ClassMemberDB.class_id == class_id)))
    if _is_platform_admin(user):
        return q
    if user.school_id:
        return q.filter(UserDB.school_id == user.school_id)
    return q.filter(UserDB.school_id.is_(None))


def class_in_scope(db: Session, user: UserDB, class_id: str) -> ClassDB:
    query = teacher_classes(db, user) if user.role == "TEACHER" else db.query(ClassDB)
    klass = query.filter_by(id=class_id).first()
    if user.role not in STAFF_ROLES or klass is None or not (_is_platform_admin(user) or klass.school_id == user.school_id):
        raise HTTPException(status_code=404, detail="Class not found")
    return klass


def class_reports(db: Session, user: UserDB, class_id: Optional[str]):
    """A class selection narrows reports to the taught grade and subject as well as the roster."""
    reports = db.query(DiagnosticReportDB).filter(
        report_visible(db, user), DiagnosticReportDB.student_id.in_(student_ids_in_scope(db, user, class_id)))
    if class_id:
        k = class_in_scope(db, user, class_id)
        reports = reports.filter(DiagnosticReportDB.grade_level == k.grade_level, DiagnosticReportDB.subject == k.subject)
    return reports


def reports_for_topic(db, viewer, topic):
    """A multi-subject teacher must link a follow-up to the matching course."""
    c, r = CurriculumRecordDB, DiagnosticReportDB
    course = db.query(c.class_level, c.subject).filter_by(id=canonical_id(topic), record_type="concept")
    return class_reports(db, viewer, None).filter(tuple_(r.grade_level, r.subject).in_(course))


def class_topics(db: Session, user: UserDB, class_id: str):
    k = class_in_scope(db, user, class_id)
    return db.query(CurriculumRecordDB.id).filter_by(record_type="concept", class_level=k.grade_level, subject=k.subject)


def activity_topics(db, staff, class_id, grade, subject, only):
    """Match the report filters when counting practice, interventions and completions."""
    if not class_id and grade is None and (not subject or subject.lower() == "all"):
        return only
    query = (class_topics(db, staff, class_id) if class_id
             else db.query(CurriculumRecordDB.id).filter_by(record_type="concept"))
    if grade is not None:
        query = query.filter(CurriculumRecordDB.class_level == grade)
    if subject and subject.lower() != "all":
        query = query.filter(CurriculumRecordDB.subject.ilike(f"%{subject}%"))
    ids = {cid for (cid,) in query}
    return ids if only is None else only & ids


def can_manage_class(user: UserDB, klass: ClassDB) -> bool:
    """Admins manage every class in their school; a teacher manages the classes they teach."""
    return user.role == "ADMIN" or klass.teacher_id == user.id


def in_scope(db: Session, viewer: UserDB, target_user_id: str) -> bool:
    if viewer.role == "TEACHER":
        return student_ids_in_scope(db, viewer).filter(UserDB.id == target_user_id).first() is not None
    if _is_platform_admin(viewer):
        return db.query(UserDB.id).filter_by(id=target_user_id, role="STUDENT").first() is not None
    if viewer.role != "ADMIN" or not viewer.school_id:
        return False
    target = db.query(UserDB.school_id).filter(UserDB.id == target_user_id).first()
    return target is not None and target[0] == viewer.school_id


def can_view_student(db: Session, user: UserDB, student_id: str) -> bool:
    if user.id == student_id:
        return True
    if user.role in STAFF_ROLES or _is_platform_admin(user):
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
