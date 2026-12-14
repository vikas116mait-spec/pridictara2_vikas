from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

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

engine = create_engine(
    db_url,
    connect_args={"check_same_thread": False} if is_sqlite else {},
    pool_pre_ping=not is_sqlite,
    echo=False,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (columns are stored as naive UTC)."""
    return datetime.now(UTC).replace(tzinfo=None)


def iso(dt):
    """ISO-8601 string for a naive-UTC datetime, marked with a 'Z' suffix."""
    return dt.isoformat() + "Z" if dt else None


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
