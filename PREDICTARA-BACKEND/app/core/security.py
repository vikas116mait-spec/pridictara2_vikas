import functools
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any, Dict, Optional

import bcrypt
import jwt

from app.core.config import settings

# bcrypt only uses the first 72 bytes of a password.
_BCRYPT_MAX_BYTES = 72


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=settings.PASSWORD_HASH_ROUNDS)
    return bcrypt.hashpw(password.encode("utf-8")[:_BCRYPT_MAX_BYTES], salt).decode("utf-8")


@functools.cache
def _dummy_hash() -> bytes:
    # Made on first use rather than at import: one hash takes seconds on a small server, and every start paid it.
    return hash_password("timing-equalizer").encode("utf-8")


def burn_password_check(password: str) -> None:
    """
    Spend the same time as a real check, so login timing does not reveal whether an email exists. Hashes made
    before the cost went from 12 to 10 take longer until their next sign-in remakes them; while self-registration
    is on, sign-up already says whether an email is taken.
    """
    bcrypt.checkpw(password.encode("utf-8")[:_BCRYPT_MAX_BYTES], _dummy_hash())


def needs_rehash(password_hash: Optional[str]) -> bool:
    """True for a bcrypt hash made at a cost other than PASSWORD_HASH_ROUNDS. Only ask after a right password."""
    if not password_hash or not password_hash.startswith("$2"):
        return False
    try:
        return int(password_hash.split("$")[2]) != settings.PASSWORD_HASH_ROUNDS
    except (IndexError, ValueError):
        return False


def verify_password(password: str, password_hash: Optional[str]) -> bool:
    if not password_hash or not password_hash.startswith("$2"):
        # Missing or legacy (unsalted SHA-256) hash: the user must reset their password.
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:_BCRYPT_MAX_BYTES], password_hash.encode("utf-8"))
    except ValueError:
        return False


def password_version(password_hash: Optional[str]) -> str:
    """Short fingerprint of the stored hash. Tokens carry it, so changing the password signs out old tokens."""
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()[:16]


def create_access_token(user_id: str, role: str, password_hash: Optional[str] = None, *, epoch=0, school_epoch=0) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "role": role, "epoch": epoch, "school_epoch": school_epoch,
        "pwv": password_version(password_hash),
        "iat": now,
        "exp": now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
