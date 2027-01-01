from collections import Counter

from app.core.database import SessionLocal
from app.data.sample_skills import SAMPLE_SKILLS
from app.models.db_models import AssessmentSessionDB
from app.services.bank_tests import bank_target, make_bank_test
from app.services.bloom import coverage, distribution
from app.services.cognitive import cognitive_profile

API = "/api/v1"
GEN = API + "/diagnostic/generate"
PER = "CH06_PER"


def test_sample_corrections_are_specific_to_the_question():
    assert SAMPLE_SKILLS["What is the perimeter of a rectangle 12 cm long and 7 cm wide?"] == "apply"
    assert SAMPLE_SKILLS["Riya says every odd number is prime. Which number shows that Riya is wrong?"] == "evaluate"


def test_all_maths_chapters_have_provisional_coverage(client, tokens):
    with SessionLocal() as db:
        combined = bank_target(db, "subject", 6, "Mathematics")
        chapters = combined["chapter_ids"]
        assert len(chapters) == 10
        for target in [combined, *[bank_target(db, "chapter", 6, "Mathematics", c) for c in chapters]]:
            result = make_bank_test(db, target, tokens["student"]["id"], "mixed", comprehensive=True)
            items = result["questions"]
            assert len({q.id for q in items}) == 19 and result["total_questions"] == 20
            assert Counter(q.bloom_level for q in items) == distribution()
            expected = set(target.get("chapter_ids") or [target["chapter_id"]])
            assert {q.chapter_id for q in items} == expected
            assert result["written_task"]["chapter_id"] in expected
            short = coverage(target, [q for q in items if q.bloom_level != "remember"])
            assert not short["available"] and short["shortage"] == {"remember": 3}


def test_comprehensive_score_and_history(client, headers):
    student = headers["student"]
    params = {"mode": "chapters", "chapter_ids": PER + ",CH07_FRC", "difficulty": "mixed"}
    plan = client.get(API + "/diagnostic/bank-options", params=params, headers=student).json()["comprehensive"]
    assert plan["available"] and plan["targets"] == {**distribution(), "create": 1}
    assert "written_task" not in client.get(GEN, params=params, headers=student).json()
    assert client.get(GEN, params={**params, "difficulty": "easy", "comprehensive": True},
                      headers=student).status_code == 422
    for score in (0, 3):
        paper = client.get(GEN, params={**params, "comprehensive": True}, headers=student).json()
        assert all("correct_option_id" not in q for q in paper["questions"])
        with SessionLocal() as db:
            questions = db.get(AssessmentSessionDB, paper["session_id"]).questions
        answers = [{"question_id": q["id"], "time_spent_seconds": 65,
                    "selected_option_id": next(o["id"] for o in q["options"] if o["is_correct"] == (i < 14))}
                   for i, q in enumerate(questions)]
        body = {"session_id": paper["session_id"], "evidence_list": answers}
        if score:
            body["written_answer"] = "Original written work with an explanation."
        url = API + "/pipeline/evaluate"
        assert client.post(url, json={**body, "evidence_list": answers[:-1]}, headers=student).status_code == 422
        result = client.post(url, json=body, headers=student)
        assert result.status_code == 200, result.text[:200]
        link = API + "/report/" + result.json()["report_id"]
        report = client.get(link, headers=student).json()
        profile = report["cognitive_profile"]
        assert len(profile["bloom_chapters"]) == 2
        assert profile["comprehensive"]["percent"] is None
        assert all(x["key"] != "create" for x in profile["bloom"])
        assert profile["written_status"] == ("submitted" if score else "open")
        assert report["creative_task"]["prompt"] == paper["written_task"]["prompt"]
        if not score:
            assert client.post(link + "/create-task/submit", headers=student, json={"text": "Unsure."}).is_success
        review = link + "/create-task/review"
        payload = {"text": "Teacher feedback", "score": score}
        assert client.post(review, headers=student, json=payload).status_code == 403
        assert client.post(review, headers=headers["teacher"], json=payload).is_success
        final = client.get(link, headers=student).json()
        assert final["evidence_summary"]["accuracy"] == round(14 / 19, 2)
        p = final["cognitive_profile"]
        assert p["comprehensive"]["percent"] == (75 if score else 70)
        assert p["bloom"][-1] == {"key": "create", "right": score, "total": 3}
        assert sum(x["key"] == "create" for ch in p["bloom_chapters"] for x in ch["bloom"]) == 1
        if score:
            assert p["history"][-2]["bloom"][-1]["right"] == 0
            assert p["bloom_subject"]["tests"] >= 2


def test_skill_guidance_needs_distinct_independent_confirmed_answers():
    items = [{"question_id": str(i), "bloom_level": "apply", "bloom_source": "teacher",
              "is_correct": i == 0, "concept_id": "PER-03", "time_spent_seconds": 80} for i in range(3)]

    def skill(rows):
        return cognitive_profile(rows)["bloom_evidence"][0]

    assert skill(items)["concept_id"] == "PER-03"
    pending = skill([{**i, "bloom_source": "suggested"} for i in items])
    assert pending["review_topic"]["id"] == "PER-03" and pending["status"] == "limited"
    for change in ({"unsure": True}, {"time_spent_seconds": 1}, {"time_spent_seconds": 0}, {"hint_used": True},
                   {"bloom_source": "gemini"}, {"question_id": "0"}, {"validation_issue": "check"}):
        result = skill([*items[:2], {**items[2], **change}])
        assert result["status"] == "limited" and "concept_id" not in result
    fast = [{**i, "question_id": "fast" + i["question_id"], "time_spent_seconds": 1} for i in items]
    assert skill(items + fast)["status"] == "limited"
