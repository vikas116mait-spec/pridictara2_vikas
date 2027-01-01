"""Eight learner profiles plus teacher metadata and fresh-recheck invariants."""
import pytest

from app.core.database import SessionLocal
from app.models.db_models import AssessmentSessionDB, DiagnosticReportDB
from app.services import adaptive
from app.services.calibration import calibrated_threshold
from app.services.question_bank import UNSURE
from app.services.question_quality import pattern
from tests.conftest import API
from tests.test_bank_tests import bank  # noqa: F401
from tests.test_pipeline import _resp, _run
from tests.test_requirements import _new_student

PATH = API + "/diagnostic/adaptive"


def probe(key, topic="main", difficulty="medium", skill="apply"):
    return {"id": key, "concept_id": topic, "prompt": key, "difficulty": difficulty,
            "bloom_level": skill, "benchmark_seconds": 100}


@pytest.mark.parametrize("right,seconds,hint,option,reason", [
    (True, 65, False, "a", "vary_skill"),
    (True, 2, False, "a", "verify_speed"),
    (True, 125, False, "a", "check_consistency"),
    (True, 50, True, "a", "verify_without_help"),
    (False, 55, False, UNSURE, "probe_uncertainty"),
    (False, 55, False, "b", "probe_foundation"),
])
def test_first_probe(right, seconds, hint, option, reason):
    state = adaptive.new_state(3, 6)
    pool = [probe("first"), probe("other", "elsewhere"), probe("simple", skill="understand"),
            probe("challenge", difficulty="hard", skill="analyse")]
    adaptive.record_answer(state, pool[0], option, right, seconds, 0, hint)
    q = adaptive.pick_next(pool, state)
    assert state["target"] == 1 and q["concept_id"] == "main"
    assert state["selections"][q["id"]]["reason"] == reason


def test_inconsistent_evidence_then_prerequisite_probe():
    state = adaptive.new_state(3, 7)
    state.update(upstream={"main": ["base"]}, primary=["main"])
    pool = [probe(k) for k in "abcd"] + [probe("foundation", "base", "easy", "remember")]
    adaptive.record_answer(state, pool[0], "x", True, 60, 0)
    adaptive.record_answer(state, pool[1], "y", False, 60, 0)
    q = adaptive.pick_next(pool, state)
    assert state["selections"][q["id"]]["reason"] == "resolve_inconsistency"
    assert state["target"] == 1
    adaptive.record_answer(state, q, "y", False, 60, 0)
    assert adaptive.pick_next(pool, state)["id"] == "foundation"
    assert state["selections"]["foundation"]["reason"] == "check_prerequisite"
    assert state["target"] == 0


def test_correct_but_only_recall_is_not_transfer():
    answers = [_resp("q2", True), _resp("q3", True)]
    for a in answers:
        a.question = a.question.model_copy(update={"difficulty": "advanced", "bloom_level": "remember"})
    report = _run(answers)
    assert report.evidence_summary["bloom"] == [{"key": "remember", "right": 2, "total": 2}]
    assert report.diagnoses[0].status == "developing"
    assert not report.diagnoses[0].transfer_evidence
    assert report.prescription[0].learning_objective


def test_uncertain_and_assisted_are_not_a_gap():
    wrong = [_resp("q2", False), _resp("q3", False)]
    for r in wrong:
        r.hint_used = True
    d = _run(wrong).diagnoses[0]
    assert d.status == "insufficient_evidence" and d.gap_status == "none"
    assert not d.error_patterns and not d.candidate_misconceptions


def test_repeated_wrong_answers_confirm_a_gap_but_only_recurring_error_types():
    answers = [_resp("q2", False), _resp("q3", False), _resp("q2", False)]
    answers[-1].question = answers[-1].question.model_copy(update={"id": "distinct", "prompt": "An independent probe"})
    d = _run(answers).diagnoses[0]
    assert d.status == "weak" and d.gap_status == "confirmed"
    assert d.detected_error_category == answers[0].mistake_kind
    assert len(d.error_patterns) == 1


def test_teacher_validation_must_improve_on_unseen_learners():
    group = [(0.78, False)] * 5 + [(0.83, True)] * 5
    assert calibrated_threshold(group * 2, 0.75) == 0.75
    assert calibrated_threshold(group * 3, 0.75) == 0.8
    assert calibrated_threshold([(0.78, True)] * 5 + [(0.65, False)] * 5 + group * 2, 0.75) == 0.75


def test_teacher_question_tags_and_duplicate_check(client, headers):
    h = headers["teacher"]
    url = API + "/knowledge-graph/question"
    body = {"concept_id": "PAT-01", "chapter_id": "CH01_PAT", "difficulty": "easy", "bloom_level": "analyse",
            "learning_objective": "Compare two repeating patterns", "prompt": "Which block repeats in ABAB?",
            "title": "Pattern", "benchmark_seconds": 80, "solution_steps": ["Split ABAB into AB and AB."],
            "options": [{"key": "A", "id": "a", "text": "AA"}, {"key": "B", "id": "b", "text": "AB", "is_correct": True}]}
    assert client.post(url + "/create", json={**body, "chapter_id": "CH02_LIN"}, headers=h).status_code == 422
    assert client.post(url + "/create", json={**body, "bloom_level": "advanced"}, headers=h).status_code == 422
    res = client.post(url + "/create", json=body, headers=h)
    assert res.status_code == 201
    qid = res.json()["question_id"]
    try:
        duplicate = {**body, "prompt": " Which   BLOCK repeats in abab? "}
        assert client.post(url + "/create", json=duplicate, headers=h).status_code == 409
        rows = client.get(url + "s", params={"concept_id": "PAT-01"}, headers=h).json()
        row = next(r for r in rows if r["id"] == qid)
        assert row["grade"] == 6 and row["subject"] == "Mathematics"
        assert row["bloom_level"] == "analyse" and row["bloom_source"] == "teacher"
        assert row["difficulty"] == "easy" and row["benchmark_seconds"] == 80
        assert row["learning_objective"] == body["learning_objective"]
        assert pattern("Find the next term 2, 4, 6") == pattern("Find the next term 3, 6, 9")
    finally:
        client.delete(url + "/" + qid, headers=h)


@pytest.mark.usefixtures("bank")
def test_fresh_recheck_after_practice_and_durable_teacher_reasons(client, headers, monkeypatch):
    from app.services.gemini_service import gemini_service
    monkeypatch.setattr(gemini_service, "api_key", "")
    learner, h = _new_student(client)
    target = {"chapter_id": "CH01_PAT", "difficulty": "mixed"}
    shown = set()
    for recheck in [False, True]:
        start = client.post(PATH + "/start", json={**target, "reassessment": recheck}, headers=h)
        assert start.status_code == 200, start.text
        view = start.json()
        sid = view["session_id"]
        with SessionLocal() as db:
            keys = {q["id"]: q for q in db.get(AssessmentSessionDB, sid).questions}
        while view["question"]:
            q = view["question"]
            assert not {"difficulty", "selection", "is_correct", "solution_steps"} & q.keys()
            assert q["prompt"] not in shown
            shown.add(q["prompt"])
            option = next(o["id"] for o in keys[q["id"]]["options"] if o["is_correct"] == recheck)
            view = client.post(f"{PATH}/{sid}/answer", headers=h, json={
                "question_id": q["id"], "selected_option_id": option, "time_spent_seconds": 60}).json()
        result = client.post(f"{PATH}/{sid}/finish", headers=h).json()
        with SessionLocal() as db:
            saved = db.get(DiagnosticReportDB, result["report_id"])
            assert saved.student_id == learner and saved.attempt.is_reassessment == recheck
        path = API + "/report/" + result["report_id"]
        student = client.get(path, headers=h).json()
        teacher = client.get(path, headers=headers["teacher"]).json()
        assert student["cognitive_profile"]["bloom"]
        assert all("selection" not in row for row in student["graded_items"])
        assert all(row["selection"]["reason"] for row in teacher["graded_items"])
        if not recheck:
            assert result["weak_concepts"]
            assert all(p["learning_objective"] and p["suggested_actions"] for p in result["prescription"])
        else:
            assert any(not v["is_projected"] and v["independent_improvement"] and v["delta"] > 0 for v in student["learning_impact"])
            assert any(d["status"] == "mastered" and len(d["independent_question_ids"]) >= 3
                       for d in result["diagnoses"])


@pytest.mark.usefixtures("bank")
def test_insufficient_fresh_stock_keeps_existing_session(client, monkeypatch):
    from app.services.gemini_service import gemini_service
    monkeypatch.setattr(gemini_service, "api_key", "")
    _, h = _new_student(client)
    target = {"mode": "concept", "concept_id": "PAT-01", "difficulty": "mixed"}
    view = client.post(PATH + "/start", json=target, headers=h).json()
    sid = view["session_id"]
    while view["question"]:
        q = view["question"]
        view = client.post(f"{PATH}/{sid}/answer", json={
            "question_id": q["id"], "selected_option_id": UNSURE, "time_spent_seconds": 60}, headers=h).json()
    assert client.post(f"{PATH}/{sid}/finish", headers=h).status_code == 200
    other = client.post(PATH + "/start", json={"chapter_id": "CH01_PAT", "difficulty": "mixed"}, headers=h).json()
    resp = client.post(PATH + "/start", json={**target, "reassessment": True}, headers=h)
    assert resp.status_code == 409 and "unused approved" in resp.json()["detail"]
    assert client.get(PATH + "/" + other["session_id"], headers=h).json()["status"] == "open"


def test_science_skill_check_and_subject_boundary(client, headers):
    from app.services.question_bank import question_specs

    learner, h = _new_student(client)
    with SessionLocal() as db:
        specs = question_specs(db, [f"MAG6-0{i}" for i in range(1, 6)])
        original = {k: v.status for k, v in specs.items()}
        try:
            for k, v in specs.items():
                if k.startswith("q_smp_"):
                    v.status = "verified"
            db.commit()
            view = client.post(PATH + "/start", json={"chapter_id": "CH04_MAG6", "difficulty": "mixed",
                               "subject": "Mathematics"}, headers=h).json()
            sid = view["session_id"]
            session = db.get(AssessmentSessionDB, sid)
            assert session.subject == "Science" and session.user_id == learner
            for _ in range(3):
                q = view["question"]
                response = {"question_id": q["id"], "selected_option_id": UNSURE,
                            "time_spent_seconds": 45, "hint_used": True}
                view = client.post(f"{PATH}/{sid}/answer", json=response, headers=h).json()
                assert client.post(f"{PATH}/{sid}/answer", json=response, headers=h).status_code == 409
            result = client.post(f"{PATH}/{sid}/finish", headers=h).json()
            path = API + "/report/" + result["report_id"]
            report = client.get(path, headers=h).json()
            assert report["subject"] == "Science" and report["student_id"] == learner
            assert all(g["unsure"] and g["hint_used"] for g in report["graded_items"])
            # The fixture teacher teaches this learner only Mathematics.
            assert client.get(path, headers=headers["teacher"]).status_code in (403, 404)
        finally:
            for key, value in original.items():
                specs[key].status = value
            db.commit()


def test_hinted_retake_does_not_claim_independent_improvement():
    answers = [_resp("q2", True), _resp("q3", True)]
    for a in answers:
        a.hint_used = True
    report = _run(answers, previous_scores={"equivalent_fractions": 0.0})
    assert report.learning_impact[0].delta == 1 and not report.learning_impact[0].independent_improvement
    assert report.prescription[0].suggested_actions == ["independent_check"]
