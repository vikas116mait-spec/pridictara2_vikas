import logging
import os
import secrets
from typing import List, Tuple

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENV_PATH = os.path.join(BASE_DIR, ".env")

logger = logging.getLogger("predictara.config")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ENV_PATH, ".env"), extra="ignore")

    PROJECT_NAME: str = "Predictara AI Academic Intelligence Platform"
    API_V1_STR: str = "/api/v1"
    # 'development' | 'production'. Production refuses to start without JWT_SECRET.
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    # Database: SQLite for local development, PostgreSQL (e.g. Supabase) in production.
    DATABASE_URL: str = "sqlite:///./predictara.db"
    # Run Alembic migrations automatically on startup.
    AUTO_MIGRATE: bool = True
    # True on serverless hosts (Vercel sets VERCEL=1): no connection pool is kept, and migrations and seeding
    # are not run at startup, because startup repeats on every cold start. Run them by hand instead.
    SERVERLESS: bool = bool(os.environ.get("VERCEL"))

    # Authentication
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 720
    # bcrypt cost for password hashes; each step doubles the time. OWASP's minimum is 10. With 0.1 CPU (Render's
    # free plan) one hash took about 1.5 s at 10 and 6.6 s at 12 in a test. A hash made at another cost is remade
    # at the account's next sign-in.
    PASSWORD_HASH_ROUNDS: int = Field(10, ge=10, le=14)

    # Login brute-force protection: failed attempts allowed per email (and per IP) per window.
    LOGIN_MAX_FAILURES: int = 5
    LOGIN_MAX_FAILURES_PER_IP: int = 30
    # Failed sign-ins allowed per account per LOGIN_ACCOUNT_WINDOW_SECONDS from all addresses together. The limits
    # above are per address, and addresses can be changed or faked, so this caps password guessing on any one account.
    LOGIN_MAX_FAILURES_PER_ACCOUNT: int = 30
    LOGIN_ACCOUNT_WINDOW_SECONDS: int = 3600
    # Wrong class codes a student may try per hour.
    JOIN_CODE_MAX_FAILURES: int = 10
    # Wrong family codes allowed per hour, per address (parent sign-up) or per parent account (adding a child).
    FAMILY_CODE_MAX_FAILURES: int = 10
    LOGIN_WINDOW_SECONDS: int = 900

    # AI tutor: messages allowed per user per window.
    TUTOR_MAX_MESSAGES: int = 20
    TUTOR_WINDOW_SECONDS: int = 600

    # Adaptive diagnostics
    ADAPTIVE_MIN_QUESTIONS: int = 15
    ADAPTIVE_MAX_QUESTIONS: int = 20
    # An unfinished test can be submitted for this long; afterwards it no longer counts as "in progress".
    SESSION_TTL_HOURS: int = 12
    # A full diagnostic must have at least this share of its questions answered to be submitted.
    MIN_ANSWERED_FRACTION: float = 0.5

    # Classes the app offers, comma-separated. Chapters of other classes stay in the database, so old reports still
    # open, but they are left out of every class list, test, sign-up form and class set-up.
    OFFERED_CLASSES: str = "6,7"

    # Self-registration. Set REGISTRATION_REQUIRES_SCHOOL_CODE=true so only people who know the code can join.
    ALLOW_SELF_REGISTRATION: bool = True
    REGISTRATION_REQUIRES_SCHOOL_CODE: bool = False

    # Set to true only when the app runs behind a reverse proxy you control (uses X-Forwarded-For for rate limits).
    TRUST_FORWARDED_FOR: bool = False

    # AI image reading: uploads allowed per user per window (each one spends a Gemini call).
    # At startup, add the sample questions (app/data/sample_questions) of the offered classes that the question bank
    # does not have yet.
    LOAD_SAMPLE_QUESTIONS: bool = True
    # Every sample question's answer key was confirmed by a separate checker who solved it without seeing the key,
    # so at startup the offered classes' sample questions are approved: new ones, and ones still waiting as drafts.
    # A question a teacher held back stays held back. Set to false to keep them as drafts for a teacher to approve.
    APPROVE_SAMPLE_QUESTIONS: bool = True
    # AI-written questions (and sample questions, with APPROVE_SAMPLE_QUESTIONS=false) wait as drafts until a teacher
    # approves them in the curriculum editor.
    # Set to false to use questions that passed the automatic answer double-check straight away.
    AI_QUESTIONS_REQUIRE_REVIEW: bool = True
    # Every test gets its own new questions, written by Gemini when the student starts it. Each one must pass the
    # automatic answer double-check, but no teacher sees it first. Saved questions fill in when Gemini cannot.
    AI_FRESH_QUESTIONS: bool = True
    # New-question tests per user per hour (about 4 Gemini calls each); after that, saved questions are used.
    AI_FRESH_TESTS_PER_HOUR: int = 4
    # Tests use only real questions (new AI-written ones that passed the double-check, and approved bank questions);
    # there are no filler questions. A chapter test needs at least this many, a one-topic test at least
    # MIN_TOPIC_TEST_QUESTIONS; with fewer the student is told the chapter or topic isn't ready yet. Full length is 20.
    MIN_REAL_QUESTIONS_PER_TEST: int = 8
    MIN_TOPIC_TEST_QUESTIONS: int = 5
    # Remember, understand, apply, analyse, evaluate. The last slot is always written.
    BLOOM_DISTRIBUTION: Tuple[int, int, int, int, int] = (3, 4, 5, 4, 3)

    @field_validator("BLOOM_DISTRIBUTION")
    @classmethod
    def check_bloom_weights(cls, counts):
        if min(counts) < 1 or sum(counts) != 19:
            raise ValueError("Each skill needs a positive count and the five counts must sum to 19.")
        return counts

    IMAGE_AI_MAX_CALLS: int = 6
    IMAGE_AI_WINDOW_SECONDS: int = 3600

    # WhatsApp updates to parents (WhatsApp Business Cloud API). Coded but ON HOLD: nothing is sent until
    # WHATSAPP_ENABLED=true and the other values are set. Business-initiated messages must use a template that
    # Meta has approved; it gets the message text as its one body parameter ({{1}}).
    WHATSAPP_ENABLED: bool = False
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_TEMPLATE_NAME: str = "progress_update"
    WHATSAPP_TEMPLATE_LANGUAGE: str = "en"
    WHATSAPP_API_VERSION: str = "v21.0"

    # Seed demo users (student/teacher/admin/parent). Never enable in production.
    SEED_DEMO_DATA: bool = True
    DEMO_USER_PASSWORD: str = "Predictara@123"

    # CORS: comma-separated list of exact origins, plus an optional regex.
    CORS_ORIGINS: str = (
        "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000,"
        "https://predictara.vercel.app,https://predictara-frontend-only-poc.onrender.com"
    )
    CORS_ORIGIN_REGEX: str = ""

    # Rough-work images (read by Gemini vision). Max size of one base64-encoded image, and images per call.
    MAX_IMAGE_BASE64_CHARS: int = 4_000_000
    GEMINI_MAX_IMAGES_PER_CALL: int = 10

    # Google Gemini Flash & token safeguards
    SUPER_ADMIN_SETUP_CODE: str = ""
    SUPER_ADMIN_EMAIL: str = "superadmin@predictara.edu"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-flash-latest"
    GEMINI_MAX_CALLS_PER_MINUTE: int = 10
    GEMINI_MAX_CALLS_PER_DAY: int = 150
    GEMINI_MAX_OUTPUT_TOKENS: int = 2048
    GEMINI_CACHE_ENABLED: bool = True
    GEMINI_TIMEOUT_SECONDS: int = 30
    # Hidden "thinking" tokens per call. 0 disables thinking: measured ~95% fewer output tokens and ~2x faster
    # on Predictara's short structured tasks. Raise it only if output quality needs it.
    GEMINI_THINKING_BUDGET: int = 0
    # Separate allowance for chat. Keep the report and authoring defaults independent.
    GEMINI_TUTOR_THINKING_BUDGET: int = 256
    # Shared, database-backed caches (days). Report cache keys contain no student names.
    GEMINI_REPORT_CACHE_DAYS: int = 30
    GEMINI_TUTOR_CACHE_DAYS: int = 7
    # After this many consecutive failures, stop calling Gemini for GEMINI_COOLDOWN_SECONDS.
    GEMINI_FAILURE_THRESHOLD: int = 3
    GEMINI_COOLDOWN_SECONDS: int = 120

    # Moderator defaults (PRD Section 5); the school-level DB setting takes precedence.
    DEFAULT_MODERATOR_ENABLED: bool = True
    MODERATOR_SLA_DAYS: int = 3

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() in ("production", "prod")

    @property
    def offered_classes(self) -> Tuple[int, ...]:
        return tuple(sorted({int(c) for c in self.OFFERED_CLASSES.split(",") if c.strip()}))

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip() and o.strip() != "*"]


settings = Settings()

if not settings.JWT_SECRET:
    if settings.is_production:
        raise RuntimeError("JWT_SECRET must be set when ENVIRONMENT=production")
    # Development only: tokens become invalid whenever the server restarts.
    settings.JWT_SECRET = secrets.token_urlsafe(48)
    logger.warning("JWT_SECRET not set; using a random per-process secret (development only).")

if not settings.offered_classes:
    raise RuntimeError("OFFERED_CLASSES must name at least one class, for example 6,7")

if settings.is_production and settings.SEED_DEMO_DATA:
    logger.warning("SEED_DEMO_DATA is enabled in production; demo accounts will be created.")
