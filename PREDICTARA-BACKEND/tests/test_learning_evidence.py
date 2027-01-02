import json
from datetime import timedelta

import pytest

from app.api.moderator import comparison_metrics
from app.core.database import SessionLocal, utcnow
from app.models.db_models import AssessmentSessionDB, DiagnosticReportDB, RetentionCheckDB
from app.services import ai_content
from app.services.learning_evidence import aggregate
from app.services.question_bank import question_specs
from tests.conftest import API
from tests.test_classes_messages import _account
from tests.test_requirements import _new_student

PAPER = API + "/diagnostic/generate?chapter_id=CH06_PER&comprehensive=true"
EVALUATE = API + "/pipeline/evaluate"
BATCH = API + "/knowledge-graph/bloom/batch?chapter_id=CH06_PER"
REVIEWS = API + "/knowledge-graph/questions?chapter_id=CH06_PER"


@pytest.fixture(scope="module", autouse=True)
def approved_items(client):
    # Other loader tests recreate the sample bank as drafts. Only approve this chapter's fixtures.
    from app.models.db_models import QuestionDB

    with SessionLocal() as db:
        topics = [t for t, in db.query(QuestionDB.concept_id).filter_by(chapter_id="CH06_PER").distinct()]
        changed = [spec for qid, spec in question_specs(db, topics).items()
                   if qid.startswith("q_smp_") and spec.status == "draft"]
        for spec in changed:
            spec.status = "verified"
        db.commit()
        try:
            yield
        finally:
            for spec in changed:
                spec.status = "draft"
            db.commit()


def _submission(paper):
    return {"session_id": paper["session_id"], "evidence_list": [
        {"question_id": q["id"], "selected_option_id": q["options"][0]["id"], "time_spent_seconds": 90}
        for q in paper["questions"]]}


def test_draft_batch_never_approves_or_transmits_student_work(client, headers, monkeypatch):
    assert client.post(BATCH, headers=headers["student"], json=["x"]).status_code == 403
    teacher = headers["teacher"]
    start = client.get(BATCH, headers=teacher).json()
    original = {q["id"]: q for q in client.get(REVIEWS, headers=teacher).json()}
    captured = []

    def fake(purpose, prompt, *args, **kwargs):
        assert purpose == "bank_classification"
        slots = json.loads(prompt.split("instructions. ")[-1])
        assert all(set(x) == {"slot", "prompt", "choices"} for x in slots)
        captured.extend(x["prompt"] for x in slots)
        return {"results": [{"slot": row["slot"], "bloom_level": "analyse",
                             "learning_objective": "Compare alternative approaches."} for row in reversed(slots)]}

    monkeypatch.setattr(ai_content, "_call", fake)
    progress = start
    assert len(original) == start["total"]
    assert client.post(BATCH, headers=teacher, json=start["ids"][:13]).status_code == 422
    for batch in (1, 2):
        chunk = progress["ids"][:progress["batch_size"]]
        assert client.post(BATCH, headers=teacher, json=chunk).json()["saved"] == len(chunk)
        assert client.post(BATCH, headers=teacher, json=chunk).json()["saved"] == 0
        progress = client.get(BATCH, headers=teacher).json()
        assert progress["remaining"] == start["remaining"] - batch * start["batch_size"]
        assert progress["confirmed"] == start["confirmed"]
    assert len(set(captured)) == len(captured)
    for q in client.get(REVIEWS, headers=teacher).json():
        assert original[q["id"]]["status"] == q["status"]
        if q["prompt"] in captured:
            assert q["bloom_level"] == "analyse" and q["bloom_source"] == "gemini"
    monkeypatch.setattr(ai_content, "_call", lambda *args, **kwargs: {"results": [{"slot": 0}]})
    assert client.post(BATCH, headers=teacher, json=progress["ids"][:2]).status_code == 503
    assert client.get(BATCH, headers=teacher).json()["remaining"] == progress["remaining"]


def test_explanations_are_bound_to_questions_and_private_until_release(client, headers):
    learner = headers["student"]
    paper = client.get(PAPER, headers=learner).json()
    prompts = paper["reasoning_tasks"]
    assert sorted(len(t["prompts"]) for t in prompts.values()) == [1, 2, 2, 3]
    qid = next(k for k, v in prompts.items() if v["skill"] == "apply")
    body = _submission(paper)
    for key, steps in (("unrelated", ["test"]), (qid, ["work"]), (qid, ["", "", ""])):
        invalid = {"question_id": key, "steps": steps}
        assert client.post(EVALUATE, headers=learner, json={**body, "reasoning": [invalid]}).status_code == 422
    body["reasoning"] = [{"question_id": qid, "steps": ["My method", "Calculation", ""]}]
    result = client.post(EVALUATE, headers=learner, json=body).json()
    rid = result["report_id"]
    with SessionLocal() as db:
        report = db.get(DiagnosticReportDB, rid)
        report.moderator_status = "PENDING_REVIEW"
        db.commit()
    path = API + "/report/" + rid
    assert "reasoning" not in client.get(path, headers=headers["parent"]).json()
    assert client.get(path, headers=headers["student2"]).status_code == 404
    assert client.get(path, headers=learner).json()["reasoning"]["answers"][qid]["steps"][0] == "My method"
    score = {"answers": {qid: {"scores": [2, 1, None], "feedback": "Explain your check."}}}
    for who in ("student", "parent"):
        assert client.post(path + "/reasoning", json=score, headers=headers[who]).status_code == 403
    teacher = headers["teacher"]
    wrong = {"answers": {qid: {"scores": [2, 1, 0], "feedback": "Missing"}}}
    assert client.post(path + "/reasoning", json=wrong, headers=teacher).status_code == 422
    assert client.post(path + "/reasoning", json=score, headers=teacher).is_success
    assert client.post(path + "/reasoning", json=score, headers=teacher).status_code == 409
    assert client.post(API + "/moderator/approve/" + rid, json={}, headers=teacher).is_success
    released = client.get(path, headers=headers["parent"]).json()
    assert released["reasoning"]["review"] == score["answers"] and "reviewer" not in released["reasoning"]
    assert released["evidence_summary"]["accuracy"] == result["evidence_summary"]["accuracy"]


def test_rechecks_due_windows_freshness_completion_and_scope(client, headers):
    sid, h = _new_student(client)
    paper = client.get(PAPER, headers=h).json()
    rid = client.post(EVALUATE, headers=h, json=_submission(paper)).json()["report_id"]
    path = API + "/report/" + rid
    checks = client.get(path, headers=h).json()["retention"]
    assert [c["day"] for c in checks] == [7, 15, 30]
    assert all(c["status"] == "upcoming" for c in checks)
    original_ids = {q["id"] for q in paper["questions"]}
    topics = {q["concept_id"] for q in paper["questions"]}
    for check in checks:
        url = API + "/retention/" + check["id"] + "/start"
        assert client.post(url, headers=h).status_code == 409
        assert client.post(url, headers=headers["student"]).status_code == 404
        assert client.post(url, headers=headers["teacher"]).status_code == 403
        with SessionLocal() as db:
            source = db.get(DiagnosticReportDB, rid)
            source.created_at = utcnow() - timedelta(days=check["day"], minutes=5)
            for schedule in db.query(RetentionCheckDB).filter_by(source_id=rid):
                schedule.due_at = source.created_at + timedelta(days=schedule.day)
            db.commit()
        attempt = client.post(url, headers=h)
        assert attempt.status_code == 200, attempt.text
        followup = attempt.json()
        assert 1 <= len(followup["questions"]) <= 5
        assert all(q["concept_id"] in topics and "correct_option_id" not in q for q in followup["questions"])
        assert client.post(url, headers=h).json()["session_id"] == followup["session_id"]
        new_ids = {q["id"] for q in followup["questions"]}
        assert not new_ids.intersection(original_ids)
        original_ids.update(new_ids)
        evidence = _submission(followup)
        assert client.post(EVALUATE, headers=h, json={**evidence, "evidence_list": evidence["evidence_list"][:-1]}).status_code == 422
        outcome = client.post(EVALUATE, headers=h, json=evidence)
        assert outcome.status_code == 200, outcome.text
        assert client.post(url, headers=h).status_code == 409
        row = client.get(API + "/report/" + outcome.json()["report_id"], headers=h).json()["retention"]
        assert len(row) == 1 and row[0]["comparison"]["elapsed_days"] == check["day"]
        assert row[0]["status"] == "completed"
    assert client.get(API + "/retention", headers=h).json() == []
    with SessionLocal() as db:
        assert db.query(AssessmentSessionDB).filter_by(user_id=sid, kind="retention").count() == 3


def test_confidence_is_independent_of_score_and_deduplicated():
    sample = dict(skill="apply", chapter="a", report="one", earned=0, possible=1, missed=True,
                  provisional=False, eligible=True, topic="t", name="Topic")
    items = [dict(sample, prompt=f"Find {i}", report="one" if i < 4 else "two") for i in range(6)]
    assert aggregate(items[:1] * 8, 8)["skills"]["apply"]["confidence"] == "limited"
    assert aggregate(items[:3], 1)["skills"]["apply"]["confidence"] == "medium"
    history = aggregate(items, 2)
    assert history["skills"]["apply"]["confidence"] == "high" and history["skills"]["apply"]["earned"] == 0
    assert history["skills"]["create"]["confidence"] == "none"
    assert history["chapters"][0]["cells"]["apply"]["n"] == 6
    assert history["plan"][0]["supported"]
    provisional = aggregate([dict(i, eligible=False, provisional=True) for i in items], 2)
    assert provisional["skills"]["apply"]["raw_possible"] == 6
    newer_hint = dict(items[0], eligible=False, earned=1, missed=False)
    assert aggregate([newer_hint, *items], 3)["skills"]["apply"] == history["skills"]["apply"]
    assert provisional["skills"]["apply"]["n"] == 0 and not provisional["plan"][0]["supported"]


def test_other_subject_teacher_cannot_mark_or_count_the_same_student(client, headers):
    sid, learner = _new_student(client)
    tid, science = _account(client, headers, "TEACHER", "Science Teacher")
    url = API + "/classes"
    klass = client.post(url, json={"name": "6 Science", "teacher_id": tid, "grade_level": 6, "subject": "Science"},
                        headers=headers["admin"]).json()["class"]
    assert client.post(url + "/" + klass["id"] + "/students", json={"student_ids": [sid]},
                       headers=headers["admin"]).is_success
    paper = client.get(PAPER, headers=learner).json()
    qid = next(k for k, v in paper["reasoning_tasks"].items() if v["skill"] == "understand")
    submission = {**_submission(paper), "reasoning": [{"question_id": qid, "steps": ["My idea"]}]}
    rid = client.post(EVALUATE, headers=learner, json=submission).json()["report_id"]
    with SessionLocal() as db:
        report = db.get(DiagnosticReportDB, rid)
        report.moderator_status = "PENDING_REVIEW"
        db.commit()
    path = API + "/report/" + rid
    assert client.get(path, headers=science).status_code == 404
    score = {"answers": {qid: {"scores": [1], "feedback": "More detail"}}}
    assert client.post(path + "/reasoning", json=score, headers=science).status_code == 404
    review = API + "/moderator/validation/" + rid
    assert client.get(review, headers=science).status_code == 404
    topics = client.get(review, headers=headers["teacher"]).json()["topics"]
    assert client.post(review, headers=headers["teacher"], json={"topics": {t["id"]: "ok" for t in topics}}).is_success
    assert client.get(API + "/moderator/benchmark", headers=science).json()["reports"] == 0


def test_skill_benchmark_abstains_and_is_not_public(client, headers):
    _, h = _new_student(client)
    paper = client.get(PAPER, headers=h).json()
    rid = client.post(EVALUATE, headers=h, json=_submission(paper)).json()["report_id"]
    with SessionLocal() as db:
        rep = db.get(DiagnosticReportDB, rid)
        rep.moderator_status = "PENDING_REVIEW"
        db.commit()
    teacher = headers["teacher"]
    url = API + "/moderator/validation/" + rid
    evidence = client.get(url, headers=teacher).json()
    assert "apply" in evidence["skills"] and "model" not in str(evidence.keys())
    ratings = {"topics": {t["id"]: "unsure" for t in evidence["topics"]}, "skills": {"apply": "gap"}}
    result = client.post(url, headers=teacher, json=ratings).json()
    assert result["skills"][0]["agree"] is None
    url = API + "/moderator/benchmark"
    assert client.get(url, headers=h).status_code == 403
    assert client.get(url, headers=teacher).json()["skills"]["apply"]["inconclusive"] >= 1
    m = comparison_metrics([{"teacher": a, "model": b} for a,b in
                            [("gap","ok"), ("ok","gap"), ("gap","gap"), ("unsure","gap")]])
    assert (m["recall"], m["precision"], m["agreement"], m["inconclusive"]) == (50, 50, 33.3, 1)
    assert comparison_metrics([])["precision"] is None
