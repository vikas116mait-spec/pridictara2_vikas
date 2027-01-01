import logging
import secrets
import uuid
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.api.deps import check_access, get_current_user, in_scope, require_admin, school_user_ids
from app.core.config import settings
from app.core.database import get_db, iso
from app.core.rate_limit import SharedSlidingWindowLimiter, hit_counters, read_counters
from app.core.security import burn_password_check, create_access_token, hash_password, needs_rehash, verify_password
from app.models.db_models import (
    AssessmentAttemptDB,
    AssessmentSessionDB,
    AssignmentDB,
    AttemptEvidenceDB,
    ClassDB,
    ClassMemberDB,
    ContactChannelDB,
    DiagnosticReportDB,
    FamilyCodeDB,
    MessageDB,
    MessageReadDB,
    ModuleCompletionDB,
    ParentStudentLinkDB,
    PlatformEventDB,
    PracticeAttemptDB,
    SchoolDB,
    TeacherInterventionDB,
    UserDB,
)
from app.models.schemas import (
    AdminUserCreateRequest,
    LoginRequest,
    ParentLinkRequest,
    PasswordChangeRequest,
    PasswordResetRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    RoleUpdateRequest,
    UserResponse,
)

router = APIRouter(tags=["auth & users"])
logger = logging.getLogger("predictara.auth")

# Failed-login counters (per email and per client IP).
# Kept in the database, so the limits hold across server instances and restarts (Render, Vercel).
login_email_limiter = SharedSlidingWindowLimiter("login_email", settings.LOGIN_MAX_FAILURES, settings.LOGIN_WINDOW_SECONDS)
login_ip_limiter = SharedSlidingWindowLimiter("login_ip", settings.LOGIN_MAX_FAILURES_PER_IP, settings.LOGIN_WINDOW_SECONDS)
login_account_limiter = SharedSlidingWindowLimiter("login_account", settings.LOGIN_MAX_FAILURES_PER_ACCOUNT,
                                                   settings.LOGIN_ACCOUNT_WINDOW_SECONDS)
# Addresses each account signed in from in the last 30 days (one event marks an email|address pair as known).
login_known_address = SharedSlidingWindowLimiter("login_known", 1, 30 * 24 * 3600)


def _too_many_attempts(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail="Too many failed login attempts. Try again later.",
        headers={"Retry-After": str(max(retry_after, 1))},
    )


def client_ip(request: Request) -> str:
    if settings.TRUST_FORWARDED_FOR:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _token(user: UserDB) -> str:
    return create_access_token(user.id, user.role, user.password_hash, epoch=user.auth_epoch,
                               school_epoch=user.school.auth_epoch if user.school else 0)


def _remake_hash(db: Session, user: UserDB, password: str) -> None:
    """
    Re-hashes a right password whose hash was made at another cost, so later sign-ins take the configured time.
    Tokens carry a fingerprint of the hash, so this signs the account's other sessions out once. A failure here
    does not stop the sign-in.
    """
    old_hash, new_hash = user.password_hash, hash_password(password)
    try:
        done = db.execute(
            update(UserDB).where(UserDB.id == user.id, UserDB.password_hash == old_hash)
            .values(password_hash=new_hash).execution_options(synchronize_session=False)
        ).rowcount
        db.commit()
        if not done:
            # The hash changed meanwhile, usually because an overlapping sign-in remade it first. The token must
            # carry the stored hash's fingerprint, and only if this password matches it (it may have been changed).
            current = db.query(UserDB.password_hash).filter(UserDB.id == user.id).scalar()
            db.rollback()
            if not verify_password(password, current):
                raise HTTPException(status_code=401, detail="Invalid email or password")
            new_hash = current
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Could not update the password hash of user %s", user.id, exc_info=True)
        return
    set_committed_value(user, "password_hash", new_hash)


class OwnerSetup(PasswordResetRequest):
    setup_code: str = Field(min_length=32, max_length=256)


@router.post("/auth/setup-owner")
def activate_owner(payload: OwnerSetup, request: Request, db: Session = Depends(get_db)):
    """A deployment-specific secret can complete provisioning once and cannot reset any password."""
    key = "owner-setup|" + client_ip(request)
    if login_ip_limiter.is_limited(key):
        raise _too_many_attempts(60)
    setup = settings.SUPER_ADMIN_SETUP_CODE
    if len(setup) < 32 or not secrets.compare_digest(setup.encode(), payload.setup_code.encode()):
        login_ip_limiter.check_and_hit(key)
        raise HTTPException(403, "Invalid or expired setup code.")
    if len(payload.new_password) < 12 or payload.new_password == setup:
        raise HTTPException(422, "Choose a different password of at least 12 characters.")
    pending = db.query(UserDB).filter_by(email=settings.SUPER_ADMIN_EMAIL.strip().lower(), active=False,
                                         role="SUPER_ADMIN", school_id=None, password_hash=None)
    row = pending.first()
    if not row or not pending.update({UserDB.active: True, UserDB.password_hash: hash_password(payload.new_password)},
                                    synchronize_session=False):
        raise HTTPException(409, "No pending owner setup. Sign in with your existing password.")
    db.add(PlatformEventDB(actor_id=row.id, action="Platform owner activated", target_id=row.id))
    db.commit()
    return {"email": row.email}


@router.get("/auth/config")
def auth_config(db: Session = Depends(get_db)):
    """Public settings the sign-in pages need."""
    return {
        "self_registration": settings.ALLOW_SELF_REGISTRATION,
        "school_code_required": settings.REGISTRATION_REQUIRES_SCHOOL_CODE or db.query(SchoolDB).count() > 1,
    }


def user_response(user: UserDB, token: Optional[str] = None) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        grade_level=user.grade_level or 6,
        section=user.section,
        school_id=user.school_id,
        target_goal=user.target_goal,
        token=token,
    )


def _scoped_user(db: Session, viewer: UserDB, user_id: str) -> UserDB:
    """Look up a user the (admin) viewer may manage; 404 if missing or in another school."""
    user = db.query(UserDB).filter_by(id=user_id).first()
    if not user or not in_scope(db, viewer, user_id):
        raise HTTPException(status_code=404, detail="User not found")
    if user.role in ("ADMIN", "SUPER_ADMIN"):
        raise HTTPException(403, "Only the platform owner manages administrators")
    return user


def user_summary(u: UserDB) -> dict:
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
        "grade_level": u.grade_level,
        "section": u.section,
        "school_id": u.school_id,
        "created_at": iso(u.created_at),
    }


# -------------------------------------------------------------
# Login / registration / own account
# -------------------------------------------------------------
@router.post("/auth/login", response_model=UserResponse)
def login_user(payload: LoginRequest, request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Authenticates with email and password and returns a bearer token. Repeated failures are throttled."""
    email = payload.email.strip().lower()
    ip = client_ip(request)
    # The per-email counter is kept per client address, so wrong guesses from one place lock out only that place.
    email_key = f"{email}|{ip}"
    # The account-wide counter caps guessing from many addresses at once. A right password does not reset it, so a
    # guesser gains nothing when the owner signs in. When it is full, addresses the owner signed in from in the last
    # 30 days may still try (within their own per-address limit), so a stranger cannot lock the owner out of the
    # places they normally use.
    checks = ((login_email_limiter, email_key), (login_ip_limiter, ip), (login_account_limiter, email))
    known = (login_known_address, email_key)
    counts = read_counters(checks + (known,))
    for limiter, key in checks:
        if len(counts[limiter, key]) >= limiter.max_events:
            if limiter is login_account_limiter and counts[known]:
                continue
            raise _too_many_attempts(limiter.retry_after_events(counts[limiter, key]))

    user = db.query(UserDB).filter_by(email=email).first()
    if user is None:
        burn_password_check(payload.password)
        ok = False
    else:
        ok = verify_password(payload.password, user.password_hash)
    if not ok:
        hit_counters(checks)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if counts[login_email_limiter, email_key] or login_email_limiter._memory_events(email_key):
        login_email_limiter.reset(email_key)
    # Checked only after the password is right, so it tells a stranger nothing about the account.
    if payload.role and payload.role.strip().upper() != user.role and not (payload.role.upper() == "ADMIN" and user.role == "SUPER_ADMIN"):
        raise HTTPException(status_code=403, detail=f"This is a {user.role.lower()} account. Choose \"{user.role.title()}\" above and sign in again.")
    check_access(user)
    if needs_rehash(user.password_hash):
        _remake_hash(db, user, payload.password)
    if not counts[known]:
        background_tasks.add_task(login_known_address.check_and_hit, email_key)  # after the reply, so no wait
    return user_response(user, token=_token(user))


@router.post("/auth/register", response_model=UserResponse, status_code=201)
def register_user(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """
    Self-registration. Creates a STUDENT account, or with a child's family code a PARENT account linked to that
    child. Teachers and admins are created by an admin.
    """
    if payload.family_code:
        return _register_parent(payload, request, db)
    if not settings.ALLOW_SELF_REGISTRATION:
        raise HTTPException(status_code=403, detail="Self-registration is turned off. Ask your school admin for an account.")
    if not payload.school_code and (settings.REGISTRATION_REQUIRES_SCHOOL_CODE or db.query(SchoolDB).count() > 1):
        raise HTTPException(status_code=400, detail="Enter the school code your teacher gave you")
    email = payload.email.strip().lower()
    if db.query(UserDB).filter_by(email=email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    school = None
    if payload.school_code:
        school = db.query(SchoolDB).filter_by(code=payload.school_code.strip().upper()).first()
        if not school:
            raise HTTPException(status_code=400, detail="Unknown school code")
    elif db.query(SchoolDB).count() == 1:
        # Single-school deployment: join the only school.
        school = db.query(SchoolDB).first()

    if school and not school.active:
        raise HTTPException(400, "School is not accepting registrations")
    user = UserDB(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=email,
        full_name=payload.full_name.strip(),
        role="STUDENT",
        password_hash=hash_password(payload.password),
        grade_level=payload.grade_level or 6,
        school_id=school.id if school else None,
        section=payload.section or "A",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user_response(user, token=_token(user))


def _register_parent(payload: RegisterRequest, request: Request, db: Session) -> UserResponse:
    """
    A parent signs up with their child's family code. Allowed even when open sign-up is off: the code itself comes
    from the school or the child, and it grants nothing beyond seeing that one child.
    """
    from app.api.family import check_limit, wrong_code
    from app.services import family

    key = f"ip|{client_ip(request)}"
    check_limit(key)
    student = family.student_for_code(db, payload.family_code)
    if student is None or not student.active or (student.school and not student.school.active):
        raise wrong_code(key)
    if family.parent_count(db, student.id) >= family.MAX_PARENTS:
        raise HTTPException(status_code=409, detail="This child already has the most parent accounts allowed. Ask the school for help.")
    email = payload.email.strip().lower()
    if db.query(UserDB).filter_by(email=email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists. Sign in and add your child on the My children page.")
    parent = UserDB(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=email,
        full_name=payload.full_name.strip(),
        role="PARENT",
        password_hash=hash_password(payload.password),
        grade_level=student.grade_level or 6,
        school_id=student.school_id,
        section=None,
    )
    db.add(parent)
    db.flush()
    family.link(db, parent, student)
    db.commit()
    db.refresh(parent)
    return user_response(parent, token=_token(parent))


@router.get("/auth/me", response_model=UserResponse)
def get_me(current: UserDB = Depends(get_current_user)):
    return user_response(current)


@router.get("/auth/me/{user_id}", response_model=UserResponse)
def get_user_by_id(user_id: str, current: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """Kept for older clients. Users may fetch themselves; admins may fetch anyone."""
    if user_id != current.id and (current.role != "ADMIN" or not in_scope(db, current, user_id)):
        raise HTTPException(status_code=404, detail="User not found")
    user = db.query(UserDB).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user_response(user)


@router.post("/auth/change-password")
def change_password(
    payload: PasswordChangeRequest, current: UserDB = Depends(get_current_user), db: Session = Depends(get_db)
):
    if not verify_password(payload.current_password, current.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current.password_hash = hash_password(payload.new_password)
    db.commit()
    # Every older token stops working now; hand back a fresh one so this device stays signed in.
    return {"message": "Password updated", "token": _token(current)}


@router.put("/user/profile", response_model=UserResponse)
def update_user_profile(
    payload: ProfileUpdateRequest, current: UserDB = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Updates the caller's profile. Admins may pass user_id to edit someone else."""
    user = current
    if payload.user_id and payload.user_id != current.id:
        if current.role != "ADMIN":
            raise HTTPException(status_code=403, detail="You can only edit your own profile")
        user = _scoped_user(db, current, payload.user_id)

    if payload.full_name:
        user.full_name = payload.full_name.strip()
    if payload.grade_level is not None:
        user.grade_level = payload.grade_level
    if payload.target_goal:
        user.target_goal = payload.target_goal.strip()
    db.commit()
    db.refresh(user)
    return user_response(user)


# -------------------------------------------------------------
# Admin: user management
# -------------------------------------------------------------
@router.get("/auth/users")
def list_all_users(admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    q = db.query(UserDB)
    q = q.filter(UserDB.school_id == admin.school_id, UserDB.role != "SUPER_ADMIN")
    users = q.order_by(UserDB.created_at.desc()).all()
    subjects = {}
    taught = db.query(ClassDB.teacher_id, ClassDB.subject).filter(ClassDB.teacher_id.isnot(None))
    if admin.school_id:
        taught = taught.filter(ClassDB.school_id == admin.school_id)
    for teacher_id, subject in taught.distinct():
        subjects.setdefault(teacher_id, []).append(subject)
    return [{**user_summary(u), "teaching_subjects": sorted(subjects.get(u.id, []))} for u in users]


@router.post("/auth/user/create", status_code=201)
def admin_create_user(
    payload: AdminUserCreateRequest, admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)
):
    email = payload.email.strip().lower()
    if db.query(UserDB).filter_by(email=email).first():
        raise HTTPException(status_code=409, detail="User with this email already exists.")
    if payload.role == "ADMIN":
        raise HTTPException(403, "Only the platform owner appoints school admins")
    new_user = UserDB(
        id=f"usr_{uuid.uuid4().hex[:12]}",
        email=email,
        full_name=payload.full_name.strip(),
        role=payload.role,
        password_hash=hash_password(payload.password),
        grade_level=payload.grade_level or 6,
        section=payload.section or "A",
        school_id=admin.school_id,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {
        "message": f"User {new_user.full_name} created with role {new_user.role}.",
        "user": user_summary(new_user),
    }


@router.delete("/auth/user/{user_id}")
def delete_user(user_id: str, admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    user = _scoped_user(db, admin, user_id)
    # Remove everything that references the user first: PostgreSQL enforces these links.
    db.query(ParentStudentLinkDB).filter(
        (ParentStudentLinkDB.parent_id == user_id) | (ParentStudentLinkDB.student_id == user_id)
    ).delete(synchronize_session=False)
    attempt_ids = [a for (a,) in db.query(AssessmentAttemptDB.id).filter(AssessmentAttemptDB.user_id == user_id)]
    if attempt_ids:
        db.query(DiagnosticReportDB).filter(DiagnosticReportDB.attempt_id.in_(attempt_ids)).delete(synchronize_session=False)
        db.query(AttemptEvidenceDB).filter(AttemptEvidenceDB.attempt_id.in_(attempt_ids)).delete(synchronize_session=False)
        db.query(AssessmentAttemptDB).filter(AssessmentAttemptDB.id.in_(attempt_ids)).delete(synchronize_session=False)
    db.query(DiagnosticReportDB).filter(DiagnosticReportDB.student_id == user_id).delete(synchronize_session=False)
    for model in (AssessmentSessionDB, ModuleCompletionDB, PracticeAttemptDB):
        db.query(model).filter(model.user_id == user_id).delete(synchronize_session=False)
    db.query(TeacherInterventionDB).filter(TeacherInterventionDB.student_id == user_id).delete(synchronize_session=False)
    # Classes, assignments and messages: the user's own rows go, rows that only mention them keep their content.
    db.query(ClassMemberDB).filter(ClassMemberDB.student_id == user_id).delete(synchronize_session=False)
    db.query(MessageDB).filter(MessageDB.student_id == user_id).delete(synchronize_session=False)
    db.query(MessageReadDB).filter((MessageReadDB.user_id == user_id) | (MessageReadDB.student_id == user_id)).delete(synchronize_session=False)
    db.query(ContactChannelDB).filter(ContactChannelDB.user_id == user_id).delete(synchronize_session=False)
    db.query(FamilyCodeDB).filter(FamilyCodeDB.student_id == user_id).delete(synchronize_session=False)
    db.query(MessageDB).filter(MessageDB.sender_id == user_id).update({MessageDB.sender_id: None}, synchronize_session=False)
    db.query(ClassDB).filter(ClassDB.teacher_id == user_id).update({ClassDB.teacher_id: None}, synchronize_session=False)
    db.query(AssignmentDB).filter(AssignmentDB.created_by == user_id).update({AssignmentDB.created_by: None}, synchronize_session=False)
    db.delete(user)
    db.commit()
    return {"message": f"User {user_id} deleted."}


@router.patch("/auth/user/{user_id}/role", response_model=UserResponse)
def update_user_role(
    user_id: str, payload: RoleUpdateRequest, admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)
):
    if user_id == admin.id and payload.role != "ADMIN":
        raise HTTPException(status_code=400, detail="You cannot remove your own admin role")
    if payload.role == "ADMIN":
        raise HTTPException(403, "Only the platform owner appoints school admins")
    user = _scoped_user(db, admin, user_id)
    if user.role == "PARENT" and payload.role != "PARENT":
        db.query(ParentStudentLinkDB).filter(ParentStudentLinkDB.parent_id == user_id).delete(synchronize_session=False)
    if user.role == "TEACHER" and payload.role != "TEACHER":
        db.query(ClassDB).filter_by(teacher_id=user_id).update({ClassDB.teacher_id: None}, synchronize_session=False)
    if user.role == "STUDENT" and payload.role != "STUDENT":
        db.query(ClassMemberDB).filter_by(student_id=user_id).delete(synchronize_session=False)
        db.query(ParentStudentLinkDB).filter_by(student_id=user_id).delete(synchronize_session=False)
    user.auth_epoch += 1
    user.role = payload.role
    db.commit()
    db.refresh(user)
    return user_response(user)


@router.post("/auth/user/{user_id}/reset-password")
def admin_reset_password(
    user_id: str, payload: PasswordResetRequest, admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)
):
    """Sets a new password for a user (e.g. accounts created before passwords were enforced)."""
    user = _scoped_user(db, admin, user_id)
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": f"Password reset for {user.email}"}


# -------------------------------------------------------------
# Admin: parent-student links
# -------------------------------------------------------------
@router.get("/auth/parent-links")
def list_parent_links(admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    q = db.query(ParentStudentLinkDB)
    scope = school_user_ids(db, admin)
    if scope is not None:
        q = q.filter(ParentStudentLinkDB.student_id.in_(scope))
    links = q.all()
    return [{"id": lk.id, "parent_id": lk.parent_id, "student_id": lk.student_id, "created_at": iso(lk.created_at)} for lk in links]


@router.post("/auth/parent-links", status_code=201)
def create_parent_link(payload: ParentLinkRequest, admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    parent = db.query(UserDB).filter_by(id=payload.parent_id).first()
    student = db.query(UserDB).filter_by(id=payload.student_id).first()
    if parent and not in_scope(db, admin, parent.id):
        parent = None
    if student and not in_scope(db, admin, student.id):
        student = None
    if not parent or parent.role != "PARENT":
        raise HTTPException(status_code=400, detail="parent_id must be an existing PARENT user")
    if not student or student.role != "STUDENT":
        raise HTTPException(status_code=400, detail="student_id must be an existing STUDENT user")
    if db.query(ParentStudentLinkDB).filter_by(parent_id=parent.id, student_id=student.id).first():
        raise HTTPException(status_code=409, detail="Link already exists")
    link = ParentStudentLinkDB(parent_id=parent.id, student_id=student.id)
    db.add(link)
    db.commit()
    return {"id": link.id, "parent_id": link.parent_id, "student_id": link.student_id}


@router.delete("/auth/parent-links/{link_id}")
def delete_parent_link(link_id: str, admin: UserDB = Depends(require_admin), db: Session = Depends(get_db)):
    link = db.query(ParentStudentLinkDB).filter_by(id=link_id).first()
    if not link or not in_scope(db, admin, link.student_id):
        raise HTTPException(status_code=404, detail="Link not found")
    db.delete(link)
    db.commit()
    return {"message": "Link removed"}


@router.get("/parent/children")
def list_my_children(current: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """For a PARENT: the students linked to this account."""
    if current.role != "PARENT":
        return []
    ids = [lk.student_id for lk in db.query(ParentStudentLinkDB).filter_by(parent_id=current.id)]
    if not ids:
        return []
    return [user_summary(u) for u in db.query(UserDB).filter(UserDB.id.in_(ids))]
