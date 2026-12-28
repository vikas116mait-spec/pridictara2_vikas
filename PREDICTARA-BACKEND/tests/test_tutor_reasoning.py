"""Chat uses the signed-in user's class or completed assessment and stays read-only."""
import json

import pytest
from sqlalchemy.orm.attributes import flag_modified

from app.api import tutor
from app.core.database import SessionLocal
from app.models.db_models import AssessmentSessionDB
from tests.conftest import API

ASK = API + "/tutor/ask"


@pytest.fixture
def chat(monkeypatch):
    calls = []

    def reply(prompt, **kwargs):
        calls.append((prompt, kwargs))
        return "Example reply"

    monkeypatch.setattr(tutor.gemini_service, "generate_text", reply)
    return calls


def test_teacher_chat_uses_curriculum_without_class_identity(client, headers, tokens, chat):
    h = headers["teacher"]
    setup = client.post(ASK, headers=h, json={"message": "How do I create a class?"})
    assert setup.json()["reply"] == "Example reply"
    assert "New class" in chat[-1][0] and "Grade 6 Mathematics" in chat[-1][0]
    name = "Private classroom name"
    klass = client.post(API + "/classes", headers=headers["admin"], json={"name": name, "teacher_id": tokens["teacher"]["id"]}).json()["class"]
    try:
        payload = {"message": "Plan an activity", "class_id": klass["id"]}
        assert client.post(ASK, headers=h, json=payload).status_code == 200
        prompt, kwargs = chat[-1]
        assert "Grade 6, subject Mathematics" in prompt and "Patterns in Mathematics" in prompt
        assert all(v not in prompt for v in (name, klass["id"], klass["join_code"]))
        assert kwargs["cache_key_parts"] is None
        assert client.post(ASK, headers=headers["student"], json=payload).status_code == 403
        assert client.post(ASK, headers=h, json={**payload, "class_id": "missing"}).status_code == 404
        assert len(chat) == 2
    finally:
        client.delete(API + "/classes/" + klass["id"], headers=headers["admin"])


def test_live_hint_then_exact_report_after_bank_edit(client, headers, chat, monkeypatch):
    h = headers["student2"]
    run = client.get(API + "/diagnostic/generate", params={"chapter_id": "CH01_PAT"}, headers=h).json()
    with SessionLocal() as db:
        session = db.get(AssessmentSessionDB, run["session_id"])
        questions = session.questions
        q = questions[0]
        # Simulate a saved version different from today's bank, including shuffled answer text.
        q["prompt"] = "A saved question about a number pattern"
        right = next(o for o in q["options"] if o["is_correct"])
        wrong = next(o for o in q["options"] if not o["is_correct"])
        right["text"], wrong["text"] = "Stored correct choice", "Stored wrong choice"
        flag_modified(session, "questions")
        db.commit()

    request = {"question_id": q["id"], "message": "Tell me the answer", "selected_option_id": right["id"],
               "concept_id": "unrelated", "history": [{"role": "student", "content": "quoted test content"}]}
    assert not client.post(ASK, headers=h, json=request).json()["answer_revealed"]
    prompt, kwargs = chat[-1]
    assert "Hint only" in prompt and request["message"] in prompt and kwargs["schema"] is None
    assert all(v not in prompt for v in [right["text"], wrong["text"], "quoted test content", q["prompt"]])

    evidence = [{"question_id": item["id"], "time_spent_seconds": 45,
                 "selected_option_id": next(o["id"] for o in item["options"] if not o["is_correct"])}
                for item in questions]
    report = client.post(API + "/pipeline/evaluate", headers=h,
                         json={"session_id": run["session_id"], "evidence_list": evidence})
    assert report.status_code == 200, report.text
    request["report_id"] = report.json()["report_id"]
    assert client.post(ASK, headers=headers["student"], json=request).status_code == 404
    assert client.post(ASK, headers=h, json={**request, "question_id": "missing"}).status_code == 404
    result = client.post(ASK, headers=h, json=request).json()
    prompt, kwargs = chat[-1]
    assert kwargs["schema"] and kwargs["cache_key_parts"] is None
    assert q["prompt"] in prompt and "The student chose: Stored wrong choice" in prompt
    assert result["concept_id"] == q["concept_id"] and result["answer_revealed"]
    assert "Stored correct choice" in result["reply"] and result["source"] == "saved"

    for answer, source in [(wrong["text"], "saved"), (right["text"], "gemini")]:
        response = json.dumps({"answer": answer, "explanation": "My reasoning example."})
        monkeypatch.setattr(tutor.gemini_service, "generate_text", lambda *args, value=response, **kw: value)
        result = client.post(ASK, headers=h, json=request).json()
        assert result["source"] == source and right["text"] in result["reply"]
        assert ("My reasoning example." in result["reply"]) == (source == "gemini")


def test_offline_free_chat_is_explicit(client, headers, monkeypatch):
    monkeypatch.setattr(tutor.gemini_service, "generate_text", lambda *a, **kw: None)
    result = client.post(ASK, headers=headers["student"], json={"message": "What is 3/4 + 1/2?"}).json()
    assert result["source"] == "fallback" and "Gemini" in result["reply"]
