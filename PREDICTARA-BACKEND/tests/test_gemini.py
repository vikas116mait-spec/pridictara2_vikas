import json

import pytest
import requests

from app.services import gemini_service as gs_module
from app.services.gemini_service import GeminiFlashService


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or json.dumps(payload or {})

    def json(self):
        return self._payload


def _ok(reports=None):
    reports = reports or {
        "student_report": "s", "parent_report": "p", "teacher_report": "t", "admin_summary": "a",
    }
    return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": json.dumps(reports)}]}}]})


@pytest.fixture(autouse=True)
def clean_llm_tables(client):
    """The cache and usage log live in the database: isolate each test (client fixture ensures tables exist)."""
    from app.core.database import SessionLocal
    from app.models.db_models import LLMCacheDB, LLMCallDB

    db = SessionLocal()
    db.query(LLMCacheDB).delete()
    db.query(LLMCallDB).delete()
    db.commit()
    db.close()
    yield


@pytest.fixture
def service():
    svc = GeminiFlashService()
    svc.api_key = "test-key-123456"
    svc.failure_threshold = 3
    svc.cooldown_seconds = 60
    return svc


@pytest.fixture
def calls(monkeypatch):
    log = []
    responses = []

    def fake_post(url, headers=None, json=None, timeout=None):
        log.append({"url": url, "headers": headers, "json": json})
        r = responses.pop(0) if responses else _ok()
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(gs_module.requests, "post", fake_post)
    return log, responses


ARGS = dict(student_name="Asha", grade=7, subject="Science", weak_concepts=["Magnets"],
            prerequisite_gaps=["Forces"], risk_level="HIGH",
            evidence_summary={"total_questions": 10, "correct_answers": 7, "accuracy": 0.7,
                              "avg_time_per_question": 42, "error_distribution": {"IMPULSIVE_GUESS": 2}})


def test_key_sent_in_header_not_url(service, calls):
    log, _ = calls
    service.generate_three_tier_reports(**ARGS)
    assert "key=" not in log[0]["url"]
    assert log[0]["headers"]["x-goog-api-key"] == "test-key-123456"


def test_prompt_uses_real_evidence_values(service, calls):
    log, _ = calls
    service.generate_three_tier_reports(**ARGS)
    prompt = log[0]["json"]["contents"][0]["parts"][0]["text"]
    assert '"correct": 7' in prompt and '"pace": "typical"' in prompt


def test_success_is_cached(service, calls):
    log, _ = calls
    first = service.generate_three_tier_reports(**ARGS)
    second = service.generate_three_tier_reports(**ARGS)
    assert first.source == "gemini" and second.source == "gemini"
    assert len(log) == 1


def test_fallback_is_not_cached_and_matches_subject(service, calls):
    log, responses = calls
    responses.append(FakeResponse(500, text="boom"))
    fb = service.generate_three_tier_reports(**ARGS)
    assert fb.source == "fallback"
    assert "Science" in fb.parent_report and "fraction" not in fb.parent_report.lower()
    ok = service.generate_three_tier_reports(**ARGS)
    assert ok.source == "gemini"
    assert len(log) == 2


def test_malformed_json_falls_back(service, calls):
    _, responses = calls
    responses.append(FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]}))
    assert service.generate_three_tier_reports(**ARGS).source == "fallback"
    responses.append(_ok({"student_report": "only one key"}))
    assert service.generate_three_tier_reports(**ARGS).source == "fallback"


def test_markdown_fenced_json_is_parsed(service, calls):
    _, responses = calls
    body = json.dumps({"student_report": "s", "parent_report": "p", "teacher_report": "t", "admin_summary": "a"})
    responses.append(FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": f"```json\n{body}\n```"}]}}]}))
    assert service.generate_three_tier_reports(**ARGS).source == "gemini"


def test_failures_count_toward_limits_and_trigger_cooldown(service, calls):
    log, responses = calls
    responses.extend([requests.ConnectionError("down")] * 3)
    for _ in range(3):
        assert service.generate_three_tier_reports(**ARGS).source == "fallback"
    assert service.get_stats()["calls_in_last_minute"] == 3
    # Cooldown: no further HTTP calls even though the next response would succeed.
    assert service.generate_three_tier_reports(**ARGS).source == "fallback"
    assert len(log) == 3
    assert service.get_stats()["cooldown_active"] is True


def test_rate_limit(service, calls):
    log, _ = calls
    service.max_calls_per_minute = 2
    service.cache_enabled = False
    for _ in range(3):
        service.generate_three_tier_reports(**ARGS)
    assert len(log) == 2
    assert service.get_stats()["rate_limit_trips"] == 1


def test_404_switches_to_default_model(service, calls):
    log, responses = calls
    service.model = "gemini-nonexistent"
    responses.append(FakeResponse(404, text="not found"))
    assert service.generate_three_tier_reports(**ARGS).source == "gemini"
    assert log[-1]["url"].endswith("gemini-flash-latest:generateContent")


def test_no_key_uses_fallback_without_calls(calls):
    log, _ = calls
    svc = GeminiFlashService()
    svc.api_key = ""
    assert svc.generate_three_tier_reports(**ARGS).source == "fallback"
    assert log == []


def test_stats_do_not_expose_key(service):
    stats = service.get_stats()
    assert "test-key" not in json.dumps(stats)


def test_thinking_disabled_and_schema_enforced(service, calls):
    log, _ = calls
    service.generate_three_tier_reports(**ARGS)
    cfg = log[0]["json"]["generationConfig"]
    assert cfg["thinkingConfig"] == {"thinkingBudget": 0}
    assert cfg["responseMimeType"] == "application/json"
    assert set(cfg["responseSchema"]["required"]) == {"student_report", "parent_report", "teacher_report", "admin_summary"}


def test_report_cache_is_shared_across_students_without_names(service, calls):
    log, responses = calls
    responses.append(_ok({"student_report": "Well done {{student}}!", "parent_report": "{{student}} did well.",
                          "teacher_report": "t", "admin_summary": "a"}))
    first = service.generate_three_tier_reports(**ARGS)
    second = service.generate_three_tier_reports(**{**ARGS, "student_name": "Rohan Sharma"})
    assert len(log) == 1  # second student served from the shared cache
    prompt = log[0]["json"]["contents"][0]["parts"][0]["text"]
    assert "Asha" not in prompt  # no names sent to Gemini or stored in the cache
    assert first.student_report == "Well done Asha!"
    assert second.student_report == "Well done Rohan!"
    from app.core.database import SessionLocal
    from app.models.db_models import LLMCacheDB
    db = SessionLocal()
    payloads = [json.dumps(r.payload) for r in db.query(LLMCacheDB).all()]
    db.close()
    assert payloads and not any("Asha" in p or "Rohan" in p for p in payloads)


def test_images_are_read_in_the_same_single_call(service, calls):
    log, responses = calls
    responses.append(_ok({"student_report": "s", "parent_report": "p", "teacher_report": "t", "admin_summary": "a",
                          "rough_work": [{"question_id": "q4", "transcription": "1/4+2/3=3/7", "first_mistake": "added denominators"}]}))
    img = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    r = service.generate_three_tier_reports(**ARGS, images=[{"question_id": "q4", "data": img}, {"question_id": "q5", "data": img}])
    assert len(log) == 1
    parts = log[0]["json"]["contents"][0]["parts"]
    assert sum(1 for p in parts if "inline_data" in p) == 2
    assert parts[2]["inline_data"]["mime_type"] == "image/png"
    assert r.rough_work[0]["first_mistake"] == "added denominators"


def test_usage_is_logged_and_shared_quota_enforced(service, calls):
    log, _ = calls
    service.cache_enabled = False
    service.generate_three_tier_reports(**ARGS)
    from app.core.database import SessionLocal
    from app.models.db_models import LLMCallDB
    db = SessionLocal()
    rows = db.query(LLMCallDB).all()
    db.close()
    assert len(rows) == 1 and rows[0].purpose == "report" and rows[0].status == "ok"
    # Another worker's calls (rows in the shared table) count against this process's daily quota.
    service.max_calls_per_day = 1
    assert service.generate_three_tier_reports(**ARGS).source == "fallback"
    assert len(log) == 1


def test_tutor_cache_for_stateless_questions(service, calls):
    log, responses = calls
    responses.append(FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": "Think about common factors."}]}}]}))
    parts = {"concept": "equivalent_fractions", "message": "explain simply", "reveal": False}
    a = service.generate_text("prompt", cache_key_parts=parts)
    b = service.generate_text("prompt", cache_key_parts=parts)
    assert a == b == "Think about common factors." and len(log) == 1


def test_basic_reasoning_is_limited_to_chat(service, calls):
    log, responses = calls
    service.model = "gemini-2.5-flash"
    responses.append(FakeResponse(200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"thought": True, "text": "internal"}, {"text": "2 + 3 = 5."},
    ]}}]}))
    assert service.generate_text("2 + 3?") == "2 + 3 = 5."
    assert log[-1]["json"]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 256}
    service.generate_three_tier_reports(**ARGS)
    assert log[-1]["json"]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}
    for model in (gs_module.DEFAULT_MODEL, "gemini-3-flash-preview"):
        service.model = model
        service.generate_text("3 + 5?")
        assert log[-1]["json"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "LOW"}


def test_chat_retries_incomplete_output_and_distinguishes_prompt_changes(service, calls):
    log, responses = calls
    for reason, answer in [("MAX_TOKENS", "half a calculation"), ("STOP", "first"), ("STOP", "second")]:
        responses.append(FakeResponse(200, {"candidates": [
            {"finishReason": reason, "content": {"parts": [{"text": answer}]}}
        ]}))
    parts = {"lang": "en"}
    assert service.generate_text("x", cache_key_parts=parts) is None
    assert service.generate_text("x", cache_key_parts=parts) == "first"
    assert service.generate_text("X", cache_key_parts=parts) == "second"
    assert len(log) == 3
