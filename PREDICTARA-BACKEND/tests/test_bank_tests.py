from collections import Counter

import pytest

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.db_models import AssessmentSessionDB
from app.services.gemini_service import gemini_service
from app.services.question_bank import question_specs

API = "/api/v1"
CHAPTER = "CH01_PAT"


@pytest.fixture
def bank(client, headers, monkeypatch):
    # Even installations with working AI credentials must never call the writer for bank requests.
    monkeypatch.setattr(settings, "AI_FRESH_QUESTIONS", True)
    monkeypatch.setattr(gemini_service, "api_key", "fake")
    monkeypatch.setattr("app.services.diagnostic_generator.write_test", lambda *a: pytest.fail("unexpected AI call"))
    data = client.get(API + "/knowledge-graph/questions", params={"chapter_id": CHAPTER},
                      headers=headers["teacher"]).json()
    # Other tests may have reloaded the sample questions as drafts. Restore their state after each case.
    with SessionLocal() as db:
        specs = question_specs(db, list({q["concept_id"] for q in data}))
        original = {qid: s.status for qid, s in specs.items()}
        for qid, spec in specs.items():
            if qid.startswith("q_smp_"):
                spec.status = "verified"
        db.commit()
        try:
            yield {q["id"]: q for q in data}
        finally:
            db.expire_all()
            for qid, spec in question_specs(db, list({q["concept_id"] for q in data})).items():
                spec.status = original[qid]
            db.commit()


def _test(client, h, difficulty, **params):
    return client.get(API + "/diagnostic/generate",
                      params={"chapter_id": CHAPTER, "difficulty": difficulty, **params}, headers=h)


@pytest.mark.parametrize("level", ["mixed", "easy", "medium", "hard", "advanced"])
def test_student_bank_test(client, headers, bank, level, monkeypatch):
    h = headers["student"]
    resp = _test(client, h, level, include_answers=True)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["new_questions"] == 0 and data["source"] == "question_bank"
    qs = data["questions"]
    assert len(qs) == len({q["id"] for q in qs}) == len({q["prompt"] for q in qs}) == 20
    with SessionLocal() as db:
        issued = db.get(AssessmentSessionDB, data["session_id"]).questions
    counts = Counter(q["difficulty"] for q in issued)
    assert all("difficulty" not in q and q["title"] == q["concept_name"] for q in qs)
    assert counts == ({"easy": 6, "medium": 8, "hard": 4, "advanced": 2} if level == "mixed" else {level: 20})
    assert counts == Counter(data["difficulty_counts"])
    for q in qs:
        src = bank[q["id"]]
        assert src["use"] == "test" and q["chapter_id"] == CHAPTER
        assert next(x["difficulty"] for x in issued if x["id"] == q["id"]) == src["difficulty"]
        assert "correct_option_id" not in q and "solution_steps" not in q
        assert all("is_correct" not in o and "rationale" not in o for o in q["options"])
    evidence = [{"question_id": q["id"], "time_spent_seconds": 55, "selected_option_id":
                 next(o["id"] for o in bank[q["id"]]["options"] if o["is_correct"])} for q in qs]
    monkeypatch.setattr(gemini_service, "api_key", "")
    report = client.post(API + "/pipeline/evaluate", headers=h,
                         json={"session_id": data["session_id"], "evidence_list": evidence})
    assert report.status_code == 200 and report.json()["evidence_summary"]["correct_answers"] == 20


def test_counts_and_shortages(client, headers, bank):
    h = headers["student"]
    target = {"mode": "concept", "concept_id": "PAT-01"}
    options = client.get(API + "/diagnostic/bank-options", headers=h, params=target)
    assert options.status_code == 200
    opts = options.json()
    assert "questions" not in opts and sum(opts["mix"].values()) == 5
    gen = _test(client, h, "mixed", **target).json()
    assert len(gen["questions"]) == 5 and gen["difficulty_counts"] == opts["mix"]
    assert {q["concept_id"] for q in gen["questions"]} == {"PAT-01"}
    assert _test(client, h, "easy", **target).status_code == 409
    assert _test(client, h, "unknown").status_code == 422
    with SessionLocal() as db:
        assert db.get(AssessmentSessionDB, gen["session_id"]).status == "open"
        # Neither drafts nor held questions may pad a test, even if draft practice is enabled.
        rows = list(question_specs(db, ["PAT-01"]).values())
        rows[0].status = "draft"
        for r in rows[1:]:
            r.status = "needs_revision"
        db.commit()
    assert _test(client, h, "mixed", **target).status_code == 409


def test_adaptive_bank(client, headers, bank):
    h = headers["student"]
    url = API + "/diagnostic/adaptive"
    r = client.post(url + "/start", json={"chapter_id": CHAPTER, "difficulty": "mixed"}, headers=h)
    assert r.status_code == 200, r.text
    view = r.json()
    with SessionLocal() as db:
        session = db.get(AssessmentSessionDB, view["session_id"])
        assert {q["difficulty"] for q in session.questions} == {"easy", "medium", "hard", "advanced"}
        assert all(q["difficulty"] == bank[q["id"]]["difficulty"] for q in session.questions if q["id"] in bank)
        assert session.state["max"] == 20
    for _ in range(3):
        q = view["question"]
        assert q["id"] in bank and "is_correct" not in q["options"][0]
        correct = next(o["id"] for o in bank[q["id"]]["options"] if o["is_correct"])
        view = client.post(url + "/" + view["session_id"] + "/answer", headers=h, json={
            "question_id": q["id"], "selected_option_id": correct, "time_spent_seconds": 49}).json()
        assert "current_level" not in view["progress"] and "difficulty" not in view["question"]
        with SessionLocal() as db:
            state = db.get(AssessmentSessionDB, view["session_id"]).state
            assert state["target"] == min(3, len(state["answers"]))
