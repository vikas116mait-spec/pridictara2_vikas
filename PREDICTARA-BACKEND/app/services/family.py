"""
Family codes. Every student has one (made when first needed). A parent who types it, at sign-up or later, is
linked to that student. The code is the only thing that grants a parent access, so it is long enough not to be
guessed (8 characters from 32, about a trillion codes), wrong guesses are throttled, and staff can replace it.
"""
import secrets
from typing import Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import chunked
from app.core.rate_limit import SharedSlidingWindowLimiter
from app.models.db_models import FamilyCodeDB, ParentStudentLinkDB, UserDB

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I, which are easy to mix up when read aloud
LENGTH = 8
MAX_PARENTS = 4  # parent accounts one student's code can link

# Wrong codes per client address (sign-up) or per parent account (adding a child), per hour.
wrong_code_limiter = SharedSlidingWindowLimiter("family_code", settings.FAMILY_CODE_MAX_FAILURES, 3600)


def normalise(code: Optional[str]) -> str:
    """'abcd-efgh', 'ABCD EFGH' and 'abcdefgh' are the same code."""
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def pretty(code: str) -> str:
    return f"{code[:4]}-{code[4:]}" if len(code) == LENGTH else code


def _new_code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
        if not db.query(FamilyCodeDB).filter_by(code=code).first():
            return code


def _new_codes(db: Session, count: int) -> List[str]:
    """`count` different codes no student has yet, checked with one query per round instead of one per code."""
    codes: List[str] = []
    while len(codes) < count:
        batch = set()
        while len(batch) < count - len(codes):
            code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
            if code not in codes:
                batch.add(code)
        used = set()
        for part in chunked(batch):
            used.update(c for (c,) in db.query(FamilyCodeDB.code).filter(FamilyCodeDB.code.in_(part)))
        codes.extend(batch - used)
    return codes


def ensure_codes(db: Session, student_ids: Iterable[str]) -> Dict[str, str]:
    """ensure_code for many students at once: {student id: code}. New codes are added, not flushed. The caller commits."""
    ids = list(dict.fromkeys(student_ids))
    codes: Dict[str, str] = {}
    for part in chunked(ids):
        codes.update(db.query(FamilyCodeDB.student_id, FamilyCodeDB.code).filter(FamilyCodeDB.student_id.in_(part)).all())
    missing = [sid for sid in ids if sid not in codes]
    for sid, code in zip(missing, _new_codes(db, len(missing)), strict=True):
        db.add(FamilyCodeDB(student_id=sid, code=code))
        codes[sid] = code
    return codes


def ensure_code(db: Session, student_id: str) -> str:
    """The student's code, made now if they have none. The caller commits."""
    row = db.get(FamilyCodeDB, student_id)
    if row is None:
        row = FamilyCodeDB(student_id=student_id, code=_new_code(db))
        db.add(row)
        db.flush()
    return row.code


def replace_code(db: Session, student_id: str) -> str:
    """A new code; the old one stops working. Parents already linked stay linked. The caller commits."""
    row = db.get(FamilyCodeDB, student_id)
    if row is None:
        return ensure_code(db, student_id)
    row.code = _new_code(db)
    db.flush()
    return row.code


def student_for_code(db: Session, code: Optional[str]) -> Optional[UserDB]:
    key = normalise(code)
    if len(key) != LENGTH:
        return None
    row = db.query(FamilyCodeDB).filter_by(code=key).first()
    if row is None:
        return None
    student = db.get(UserDB, row.student_id)
    return student if student is not None and student.role == "STUDENT" else None


def short_name(student: UserDB) -> str:
    """'Aarav Sharma' -> 'Aarav S.': enough for a parent to recognise their child, no more."""
    parts = student.full_name.split()
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


def parent_count(db: Session, student_id: str) -> int:
    return db.query(ParentStudentLinkDB).filter_by(student_id=student_id).count()


def link(db: Session, parent: UserDB, student: UserDB) -> bool:
    """Links the parent to the student; False if they were already linked. The caller commits."""
    if db.query(ParentStudentLinkDB).filter_by(parent_id=parent.id, student_id=student.id).first():
        return False
    db.add(ParentStudentLinkDB(parent_id=parent.id, student_id=student.id))
    return True
