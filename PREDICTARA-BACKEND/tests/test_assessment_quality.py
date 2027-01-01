"""Assessment quality regressions from the mobile report and teacher queue audit."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.api.reports import _annotate_evidence, _score_history
from app.core.database import SessionLocal, utcnow
from app.models.db_models import CurriculumRecordDB, DiagnosticReportDB, QuestionDB
from app.services.ai_content import _valid_item
from app.services.answer_check import question_problem
from app.services.cognitive import cognitive_profile
from app.services.measurement import comparison_key, gap_state, scoped_accuracy
from app.services.question_bank import bank_questions
from tests.conftest import API
from tests.test_pipeline import _resp, _run
from tests.test_requirements import _new_student, _take
from tests.test_teacher_workspace import _report

TRIANGLE = ("A triangle has a base of 14 cm, a perpendicular height of 6 cm, and two slanted side lengths "
            "of 8 cm and 9 cm. What is its area?")


def test_mathematical_contradictions():
    answers = ["42 cm²", "21 cm²", "33 cm²", "84 cm²"]
    assert "triangle" in question_problem(TRIANGLE, answers, [0])
    assert _valid_item({"prompt": TRIANGLE, "solution_steps": ["Half the base times height."],
                        "options": [{"text": a, "is_correct": i == 0} for i, a in enumerate(answers)]}) is None
    assert question_problem("A triangle has a base of 14 cm and a height of 6 cm. What is its area?", answers, [0]) is None
    assert question_problem("A square has side 6 cm. Find its area.", ["36 cm", "36 cm²"], [0])
    assert question_problem("A rectangle has length 7 cm and width 3 cm. Find its perimeter.", ["20 cm", "21 cm"], [1])
    assert question_problem("Calculate 0.1 + 0.2", ["0.3", "0.4"], [0]) is None
    assert question_problem("What is 12 ÷ 4?", ["48", "3"], [0])
    assert question_problem("What is 12 ÷ 4?", ["48", "3"], [1]) is None
    assert question_problem("What is the area?", ["42 square cm", "42 cm^2"], [0])
    assert question_problem("A square has side 6 cm. What is half its perimeter?", ["12 cm", "24 cm"], [0]) is None


def test_invalid_questions_stay_out_of_bank_and_review(client, headers):
    h = headers["teacher"]
    url = API + "/knowledge-graph/question"
    payload = {"title": "Test key", "concept_id": "PAT-01", "prompt": "What is 2 × 4?",
               "options": [{"id": "a", "key": "A", "text": "6", "is_correct": True},
                           {"id": "b", "key": "B", "text": "8"}]}
    assert client.post(url + "/create", headers=h, json=payload).status_code == 422
    good = {**payload, "prompt": "What is 2 + 4?", "bloom_level": "apply", "learning_objective": "Add digits", "solution_steps": ["2 + 4 = 6"]}
    row = client.post(url + "/create", headers=h, json=good).json()
    qid = row["question_id"]
    try:
        assert client.put(url + "/" + qid, headers=h, json=payload).status_code == 422
        with SessionLocal() as db:
            db.get(QuestionDB, qid).prompt = payload["prompt"]
            db.commit()
            assert qid not in {q.id for q in bank_questions(db, ["PAT-01"], verified_only=True)}
            db.get(CurriculumRecordDB, row["assessment_id"]).status = "draft"
            db.commit()
        assert client.post(url + "/" + qid + "/status", headers=h, json={"status": "verified"}).status_code == 422
        assert client.post(API + "/knowledge-graph/chapter/CH01_PAT/questions/approve-drafts", headers=h).status_code == 200
        with SessionLocal() as db:
            assert db.get(CurriculumRecordDB, row["assessment_id"]).status == "draft"
        assert client.put(url + "/" + qid, headers=h, json=good).status_code == 200
    finally:
        client.delete(url + "/" + qid, headers=h)


def test_actual_timing_pattern_has_one_denominator():
    seconds = [21, 7, 24, 10, 6, 7, 6, 7, 7, 9, 9, 15, 10, 8, 8, 7, 8, 8, 10, 28]
    limits = [75]*5 + [110]*9 + [75]*4 + [140, 170]
    items = [{"time_spent_seconds": sec, "benchmark_seconds": limit, "unsure": n == 18,
              "is_correct": n not in (3, 4, 10, 18, 19)} for n, (sec, limit) in enumerate(zip(seconds, limits, strict=True), 1)]
    p = cognitive_profile(items)
    assert p["session_quality"] == {"timed": 19, "very_fast": 17, "expected_from": "question", "doubtful": True}
    m = {x["key"]: x for x in p["measures"]}
    assert (m["effort"]["part"], m["effort"]["whole"]) == (2, 19)
    assert (m["trying"]["part"], m["trying"]["whole"], m["trying"]["value"]) == (1, 2, None)
    assert p["speed"]["hasty"] == 3
    assert sum(p["speed"].values()) == 19


def test_correct_answers_keep_credit_without_certifying_rushed_or_hinted_work():
    for hinted, seconds in [(True, 60), (False, 4)]:
        answers = [_resp(q, True, seconds=seconds) for q in ("q2", "q3")]
        for r in answers:
            r.hint_used = hinted
        result = _run(answers)
        d = result.diagnoses[0]
        assert d.score == 1 and d.status == "insufficient_evidence" and not d.independent_question_ids
        assert result.risk_prediction.needs_recheck
        assert "recheck" in result.reports.teacher_report.lower()
    assert _run([_resp("q2", False), _resp("q3", False)]).diagnoses[0].score == 0


def sample(n, status, retake=False, count=3, doubtful=False):
    d = {"concept_id": "PAT-01", "status": status, "independent_question_ids": list(range(count)),
         "independent_correct": count, "evidence_status": "sufficient", "accuracy": 1, "supporting_question_ids": ["a"]}
    return SimpleNamespace(created_at=n, diagnoses_matrix=[d], grade_level=6, subject="Mathematics",
                           attempt=SimpleNamespace(is_reassessment=retake, chapter_ids=["A", "B"]),
                           evidence_summary={"session_quality": {"doubtful": doubtful}})


@pytest.mark.parametrize("candidate", [sample(2, "developing", True), sample(2, "mastered"),
                                        sample(2, "mastered", True, 2), sample(2, "mastered", True, doubtful=True),
                                        sample(1, "mastered", True), sample(2, "insufficient_evidence", True)])
def test_gap_stays_open_until_confirmed(candidate):
    sequence = [sample(1, "weak"), candidate]
    assert gap_state(sequence) == ({"PAT-01"}, set())
    sequence.append(sample(3, "mastered", True))
    assert gap_state(sequence) == (set(), {"PAT-01"})
    assert gap_state(sequence, since=4) == (set(), set())
    assert gap_state(sequence + [sample(4, "weak")]) == ({"PAT-01"}, set())


def test_selected_chapter_scoring_and_combinations():
    a, b = sample(1, "weak"), sample(2, "mastered")
    b.attempt.chapter_ids.reverse()
    assert comparison_key(a) == comparison_key(b)
    b.attempt.chapter_ids = ["B", "C"]
    assert comparison_key(a) != comparison_key(b)
    b.diagnoses_matrix.append({"concept_id": "PAT-02", "supporting_question_ids": ["a", "b", "c"], "accuracy": 0})
    assert scoped_accuracy(b, {"PAT-01"}) == 1
    assert scoped_accuracy(b, {"PAT-01", "PAT-02"}) == 0.25


def test_history_and_longitudinal_evidence(client):
    sid, _ = _new_student(client)
    t = utcnow()
    with SessionLocal() as db:
        first = _report(db, sid, t - timedelta(days=3), 0.32)
        _report(db, sid, t - timedelta(days=2), 0.2, chapter="CH02_LIN")
        _report(db, sid, t - timedelta(days=1), 0.5, subject="Science")
        last = _report(db, sid, t, 0.75)
        first.diagnoses_matrix = [{**first.diagnoses_matrix[0], "independent_question_ids": list(range(5))}]
        db.flush()
        assert [h["accuracy"] for h in _score_history(db, last)] == [0.32, 0.75]
        data = {"diagnoses_matrix": [{**last.diagnoses_matrix[0], "independent_question_ids": [4, 5, 6, 7]}],
                "cognitive_profile": {}, "graded_items": [], "risk_prediction": {}}
        _annotate_evidence(db, last, data)
        d = data["diagnoses_matrix"][0]
        assert d["evidence_count"] == 8 and d["evidence_level"] == "higher" and d["evidence_sessions"] == 2
        assert "evidence_level" not in last.diagnoses_matrix[0]


def test_teacher_judgement_is_private_one_time_and_separate_from_release(client, headers):
    sid, student = _new_student(client)
    _, result = _take(client, student, right=False)
    rid = result["report_id"]
    h = headers["teacher"]
    url = API + "/moderator/validation/" + rid
    with SessionLocal() as db:
        rep = db.get(DiagnosticReportDB, rid)
        rep.moderator_status = "PENDING_REVIEW"
        rep.created_at = utcnow() - timedelta(days=60)
        db.commit()
    def queue_item():
        return next(x for x in client.get(API + "/moderator/queue", headers=h).json() if x["id"] == rid)
    before = queue_item()
    assert before["can_validate"] and before["escalated"] and not before["ai_summary"] and not before["detected_gap"]
    for caller in (student, headers["parent"]):
        assert client.get(url, headers=caller).status_code == 403
    evidence = client.get(url, headers=h).json()["topics"]
    assert evidence and all(t["answers"] and set(t) == {"id", "name", "answers"} for t in evidence)
    assert client.post(url, headers=h, json={"topics": {"unrelated": "gap"}}).status_code == 422
    votes = {t["id"]: "gap" for t in evidence}
    votes[evidence[0]["id"]] = "unsure"
    votes[evidence[1]["id"]] = "ok"
    response = client.post(url, headers=h, json={"topics": votes})
    assert response.status_code == 200, response.text
    tally = response.json()
    assert tally["compared"] == len(evidence)-1 and tally["matched"] == len(evidence)-2 and tally["skipped"] == 1
    assert client.post(url, headers=h, json={"topics": votes}).status_code == 409
    after = queue_item()
    assert after["status"] == "PENDING" and after["validation"]["matched"] == tally["matched"]
    assert "teacher_validation" not in client.get(API + "/report/" + rid, headers=student).json()


def test_trend_filters_exclude_unrelated_activity(client, headers):
    params = {"weeks": 2, "grade": 12, "subject": "Science", "chapter_id": "missing"}
    res = client.get(API + "/analytics/class/trends", headers=headers["teacher"], params=params)
    assert res.status_code == 200
    weeks = res.json()["weeks"]
    assert len(weeks) == 2 and not any(w["evaluations"] or w["practice_attempts"] or w["modules_completed"] for w in weeks)


def test_assessment_readiness(client):
    assert client.get("/health/assessment").json() == {"assessment": "ready"}


def test_legacy_report_uses_recorded_timing_without_changing_grades(client):
    sid, _ = _new_student(client)
    with SessionLocal() as db:
        report = _report(db, sid, utcnow(), 0.75)
        original = {"concept_id": "PAT-01", "supporting_question_ids": list(range(7)), "accuracy": 0.75,
                    "reason": "Strong mastery", "status": "mastered"}
        items = [{"question_id": i, "time_spent_seconds": 25, "benchmark_seconds": 100} for i in range(7)]
        items[1]["hint_used"] = True
        items[2]["unsure"] = True
        items[3]["time_spent_seconds"] = 24
        items[4]["validation_issue"] = "Review dimensions"
        items[5]["benchmark_seconds"] = None
        items[6]["time_spent_seconds"] = 0
        data = {"diagnoses_matrix": [original], "cognitive_profile": {}, "graded_items": items, "risk_prediction": {}}
        _annotate_evidence(db, report, data)
        d = data["diagnoses_matrix"][0]
        assert d["evidence_count"] == d["evidence_sessions"] == 1
        assert d["evidence_level"] == "limited" and d["accuracy"] == 0.75
        assert "teacher" in d["reason"] and original["reason"] == "Strong mastery"
        assert data["risk_prediction"]["needs_recheck"]
