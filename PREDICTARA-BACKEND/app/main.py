import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError

from app.api.router import api_router
from app.core.config import settings
from app.core.database import engine
from app.core.init_db import seed_database
from app.core.migrate import run_migrations
from app.services.weekly_summaries import run as weekly_summaries

logging.basicConfig(
    level=settings.LOG_LEVEL.upper(),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("predictara")


async def summary_worker():
    while True:
        try:
            await asyncio.to_thread(weekly_summaries)
        except Exception:
            logger.exception("Weekly summaries failed. Retrying in one hour.")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.SERVERLESS:
        logger.info("Serverless host: skipping startup migrations and seeding")
    else:
        if settings.AUTO_MIGRATE:
            run_migrations()
        seed_database()
    worker = None if settings.SERVERLESS else asyncio.create_task(summary_worker())
    try:
        yield
    finally:
        if worker:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Backend API for the Predictara AI Academic Intelligence Platform",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-Language"],
)

@app.middleware("http")
async def _security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
        # JSON only: nothing here should ever run scripts or be framed. The API docs pages load their own scripts.
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    return response


app.include_router(api_router, prefix=settings.API_V1_STR)
# Deprecated alias kept for older frontend builds; hidden from the API docs.
app.include_router(api_router, prefix="/api", include_in_schema=False, deprecated=True)


@app.exception_handler(UnicodeEncodeError)
async def _bad_text(_request, _exc):
    return JSONResponse(status_code=422, content={"detail": "The request contains characters that cannot be stored."})


@app.exception_handler(DataError)
async def _bad_value(_request, exc):
    logger.warning("Rejected value the database cannot store: %s", str(exc.orig)[:200])
    return JSONResponse(status_code=422, content={"detail": "A value is too long or contains invalid characters."})


@app.exception_handler(IntegrityError)
async def _conflict(_request, exc):
    logger.warning("Database constraint violation: %s", str(exc.orig)[:200])
    return JSONResponse(status_code=409, content={"detail": "This change conflicts with existing data."})


@app.get("/")
def root():
    return {"status": "online", "service": "Predictara AI Backend", "version": app.version, "docs": "/docs"}


@app.get("/health")
def health():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Health check: database unreachable")
        return JSONResponse(status_code=503, content={"status": "degraded", "database": "unreachable"})
    return {"status": "ok", "database": "ok"}


@app.get("/health/assessment")
def assessment_readiness():
    """Verify that this API can read the assessment schema without retrieving any records."""
    try:
        with engine.connect() as conn:
            for query in ("SELECT bloom_level, learning_objective FROM questions WHERE 1=0",
                          "SELECT teacher_validation FROM diagnostic_reports WHERE 1=0",
                          "SELECT chapter_ids FROM assessment_attempts WHERE 1=0",
                          "SELECT chapter_ids, recipient_ids FROM assignments WHERE 1=0",
                          "SELECT weekly_since FROM classes WHERE 1=0"):
                conn.execute(text(query))
    except Exception:
        logger.exception("Assessment schema check failed")
        return JSONResponse(status_code=503, content={"assessment": "unavailable"})
    return {"assessment": "ready"}
