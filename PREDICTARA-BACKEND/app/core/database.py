from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings


def normalize_db_url(url: str) -> str:
    """Use the psycopg (v3) driver for PostgreSQL URLs."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


db_url = normalize_db_url(settings.DATABASE_URL)
is_sqlite = db_url.startswith("sqlite")

if is_sqlite:
    _engine_options = {"connect_args": {"check_same_thread": False}}
else:
    # prepare_threshold=None: no server-side prepared statements, which connection poolers in transaction
    # mode (Supabase's port 6543) do not support.
    _engine_options = {"connect_args": {"prepare_threshold": None}, "pool_pre_ping": True}
    if settings.SERVERLESS:
        # Each function instance is short-lived: let the database's own pooler do the pooling.
        _engine_options = {"connect_args": {"prepare_threshold": None}, "poolclass": NullPool}

engine = create_engine(db_url, echo=False, **_engine_options)

# expire_on_commit=False: rows loaded in a request stay usable after a commit. With the default, every row read
# after a commit was fetched again, one database round trip each (about 0.2 s against the hosted database).
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

Base = declarative_base()


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (columns are stored as naive UTC)."""
    return datetime.now(UTC).replace(tzinfo=None)


def chunked(items, size: int = 500):
    """Slices of a list, so an IN (...) list stays well under the database's limit on query parameters."""
    items = list(items)
    for i in range(0, len(items), size):
        yield items[i:i + size]


def iso(dt):
    """ISO-8601 string for a naive-UTC datetime, marked with a 'Z' suffix."""
    return dt.isoformat() + "Z" if dt else None


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
