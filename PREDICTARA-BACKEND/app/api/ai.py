from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_owner
from app.core.database import get_db
from app.models.db_models import UserDB
from app.models.schemas import LiveReportRequest
from app.services.gemini_service import gemini_service

router = APIRouter(tags=["ai"])


@router.get("/ai/usage-stats")
def get_ai_usage_stats(_: UserDB = Depends(require_admin)):
    """Gemini rate-limit, quota, cache and error metrics."""
    stats = gemini_service.get_stats()
    return {k: stats[k] for k in ("model", "api_key_configured", "cooldown_active")}


@router.get("/platform/ai")
def platform_ai(_: UserDB = Depends(require_owner)):
    stats = gemini_service.get_stats()
    return {k: stats[k] for k in ("api_key_configured", "model", "successful_calls", "fallbacks_served",
                                  "remaining_calls_today", "cooldown_active", "last_error")}


@router.get("/ai/test")
def test_gemini_api_connection(_: UserDB = Depends(require_owner)):
    """Live test call to Gemini (uses one API call)."""
    return gemini_service.test_connection()


@router.post("/ai/generate-report")
def generate_ai_report_live(payload: LiveReportRequest, _: UserDB = Depends(require_admin)):
    """Generates sample reports directly, for testing prompts."""
    reports = gemini_service.generate_three_tier_reports(
        student_name=payload.student_name,
        grade=payload.grade_level,
        subject=payload.subject,
        weak_concepts=payload.weak_concepts,
        prerequisite_gaps=payload.prerequisite_gaps,
        risk_level=payload.risk_level,
        evidence_summary=payload.evidence_summary or {},
    )
    return {"status": "SUCCESS", "model": gemini_service.model, "reports": reports.model_dump(),
            "stats": get_ai_usage_stats(_)}


@router.get("/ai/usage")
def get_llm_usage(days: int = 1, _: UserDB = Depends(require_owner), db: Session = Depends(get_db)):
    """Measured Gemini usage per feature, cache effectiveness and remaining capacity."""
    from datetime import timedelta

    from sqlalchemy import func

    from app.core.database import utcnow
    from app.models.db_models import DiagnosticReportDB, LLMCallDB

    days = max(1, min(days, 90))
    since = utcnow() - timedelta(days=days)
    rows = (
        db.query(
            LLMCallDB.purpose, LLMCallDB.status, func.count(LLMCallDB.id),
            func.coalesce(func.sum(LLMCallDB.prompt_tokens), 0), func.coalesce(func.sum(LLMCallDB.output_tokens), 0),
            func.coalesce(func.sum(LLMCallDB.thinking_tokens), 0), func.coalesce(func.avg(LLMCallDB.latency_ms), 0),
        )
        .filter(LLMCallDB.created_at >= since)
        .group_by(LLMCallDB.purpose, LLMCallDB.status)
        .all()
    )
    by_purpose: dict = {}
    for purpose, status, n, p_tok, o_tok, t_tok, avg_ms in rows:
        e = by_purpose.setdefault(purpose, {"api_calls": 0, "errors": 0, "cache_hits": 0, "prompt_tokens": 0,
                                            "output_tokens": 0, "thinking_tokens": 0, "_lat": [], "_n": 0})
        if status == "cache_hit":
            e["cache_hits"] += n
            continue
        e["api_calls"] += n
        e["errors"] += n if status == "error" else 0
        e["prompt_tokens"] += int(p_tok)
        e["output_tokens"] += int(o_tok)
        e["thinking_tokens"] += int(t_tok)
        e["_lat"].append(float(avg_ms) * n)
        e["_n"] += n
    for e in by_purpose.values():
        e["avg_latency_ms"] = round(sum(e.pop("_lat")) / max(e.pop("_n"), 1))
        served = e["api_calls"] + e["cache_hits"]
        e["cache_hit_rate"] = round(e["cache_hits"] / served, 2) if served else None

    assessments = db.query(DiagnosticReportDB).filter(DiagnosticReportDB.created_at >= since).count()
    # One assessment costs its report plus, when AI_FRESH_QUESTIONS is on, writing and checking its questions.
    spent = sum(by_purpose.get(p, {}).get("api_calls", 0) for p in ("report", "test_questions", "test_check"))
    calls_per_assessment = round(spent / assessments, 2) if assessments else None
    stats = gemini_service.get_stats()
    remaining = stats["remaining_calls_today"]
    return {
        "window_days": days,
        "by_feature": by_purpose,
        "assessments": assessments,
        "measured_calls_per_assessment": calls_per_assessment,
        "daily_limit": stats["max_calls_per_day"],
        "calls_last_24h": stats["calls_in_last_24h"],
        "remaining_today": remaining,
        "estimated_assessments_left_today": (
            int(remaining / calls_per_assessment) if calls_per_assessment else remaining
        ),
        "thinking_budget": stats["thinking_budget"],
    }
