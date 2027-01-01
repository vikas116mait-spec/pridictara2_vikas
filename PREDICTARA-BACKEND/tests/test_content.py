"""Curriculum editing, AI-drafted content (Gemini faked) and keeping staff out of class data."""

import json
import uuid

import pytest

from app.core.database import SessionLocal
from app.models.db_models import AssessmentSessionDB
from app.services import ai_content
from app.services.gemini_service import gemini_service
from tests.conftest import load_sample_bank

API = "/api/v1"


def _new_chapter(client, headers):
    prefix = "T" + uuid.uuid4().hex[:5].upper()
    r = client.post(f"{API}/curriculum/chapter/create", headers=headers["teacher"], json={
        "number": 42, "name": "Ratio and Proportion", "prefix": prefix, "domain": "Number", "class_level": 7,
        "subject": "Mathematics",
    })
    assert r.status_code == 201, r.text
    return r.json()["chapter"]["id"], prefix


def _add_teacher_questions(client, headers, concept_id, n):
    """Teacher-written questions are approved when saved, so a test can be built from them."""
    for i in range(n):
        a = i + 3
        r = client.post(f"{API}/knowledge-graph/question/create", headers=headers["teacher"], json={
            "concept_id": concept_id, "title": f"Times table {i}", "bloom_level": "apply", "learning_objective": "Multiply by eight", "prompt": f"What is {a} x 8?", "difficulty": "easy",
            "category": "basic_understanding", "solution_steps": [f"{a} x 8 = {a * 8}"],
            "options": [{"id": "a", "key": "A", "text": str(a * 8), "is_correct": True},
                        {"id": "b", "key": "B", "text": str(a + 8)}, {"id": "c", "key": "C", "text": str(a * 8 + 8)},
                        {"id": "d", "key": "D", "text": str(a * 7)}]})
        assert r.status_code == 201, r.text


def _take_test(client, h, chapter_id):
    """Generates a test on the chapter and submits it with every answer wrong."""
    gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": chapter_id}, headers=h).json()
    db = SessionLocal()
    key = {q["id"]: q for q in db.query(AssessmentSessionDB).filter_by(id=gen["session_id"]).first().questions}
    db.close()
    evidence = [{"question_id": qid, "selected_option_id": next(o["id"] for o in q["options"] if not o["is_correct"]),
                 "time_spent_seconds": 30} for qid, q in key.items()]
    return client.request("POST", f"{API}/pipeline/evaluate", headers=h, json={
        "student_id": "ignored", "session_id": gen["session_id"], "evidence_list": evidence})


def _fake_questions(n_test=6, n_practice=4, wrong_key_at=None):
    out = []
    levels = ["easy", "medium", "hard", "advanced"]
    for i in range(n_test + n_practice):
        practice = i >= n_test
        a, b = i + 2, i + 5
        out.append({
            "use": "practice" if practice else "test",
            "difficulty": levels[(i - n_test) % 4] if practice else levels[i % 3],
            "category": "concept_application",
            "prompt": f"What is {a} x {b}? (item {i})",
            "options": [
                {"text": str(a * b), "is_correct": i != wrong_key_at, "why": "Correct product."},
                {"text": str(a + b), "is_correct": i == wrong_key_at, "mistake_type": "FORMULA_CONFUSION", "why": "Added."},
                {"text": str(a * b + 1), "is_correct": False, "mistake_type": "CALCULATION_ARITHMETIC", "why": "Slip."},
                {"text": str(a * b - a), "is_correct": False, "why": "One group short."},
            ],
            "solution_steps": [f"Multiply {a} by {b}."],
        })
    return out


@pytest.fixture
def fake_gemini(monkeypatch):
    """Replaces the Gemini call: writes questions, and a checker that really solves 'a x b'."""
    state = {"questions": _fake_questions(), "check": True, "calls": []}

    def generate(purpose, parts, **kwargs):
        state["calls"].append(purpose)
        text = parts[0]["text"]
        if purpose == "content_concepts":
            return json.dumps({"concepts": [
                {"name": "Meaning of a ratio", "description": "Compare two quantities as a ratio.", "builds_on": []},
                {"name": "Equivalent ratios", "description": "Find ratios equal to a given one.", "builds_on": [0]},
                {"name": "Unitary method", "description": "Find the value of one, then many.", "builds_on": [0, 1, 7]},
            ]})
        if purpose == "content_questions":
            return json.dumps({"questions": state["questions"]})
        if purpose == "content_check":
            if not state["check"]:
                return None
            answers, n, want = [], -1, None
            for line in text.splitlines():
                line = line.strip()
                if line.startswith("Question "):
                    n += 1
                    a, b = line.split("What is ")[1].split("?")[0].split(" x ")
                    want = str(int(a) * int(b))
                elif len(line) > 2 and line[1] == ")" and line[3:] == want:
                    answers.append({"n": n, "answer": line[0]})
            return json.dumps({"answers": answers})
        return None

    monkeypatch.setattr(gemini_service, "_generate", generate)
    return state


def test_ai_drafts_concepts_and_prerequisite_links(client, headers, fake_gemini):
    ch_id, prefix = _new_chapter(client, headers)
    r = client.post(f"{API}/knowledge-graph/chapter/{ch_id}/ai/concepts", json={}, headers=headers["teacher"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert [c["id"] for c in body["concepts"]] == [f"{prefix}-02", f"{prefix}-03", f"{prefix}-04"]
    assert all(c["status"] == "draft" for c in body["concepts"])
    assert body["created_edges"] == 3  # the out-of-range index 7 is ignored
    assert client.post(f"{API}/knowledge-graph/chapter/{ch_id}/ai/concepts", json={},
                       headers=headers["student"]).status_code == 403


def test_ai_questions_are_double_checked_and_replace_placeholders(client, headers, fake_gemini):
    ch_id, prefix = _new_chapter(client, headers)
    client.post(f"{API}/knowledge-graph/chapter/{ch_id}/ai/concepts", json={}, headers=headers["teacher"])
    concept_ids = [f"{prefix}-0{i}" for i in (1, 2, 3, 4)]

    # One question has a wrong answer key: the blind second pass must throw it out.
    fake_gemini["questions"] = _fake_questions(wrong_key_at=1)
    r = client.post(f"{API}/knowledge-graph/concept/{concept_ids[0]}/ai/questions", json={}, headers=headers["teacher"])
    assert r.status_code == 201, r.text
    assert r.json()["stats"]["rejected_by_check"] == 1
    saved = r.json()["questions"]
    assert len(saved) == 9 and all(q["status"] == "draft" and q["in_use"] for q in saved)
    assert sum(q["use"] == "practice" for q in saved) == 4
    assert all(sum(o["is_correct"] for o in q["options"]) == 1 for q in saved)

    for i, cid in enumerate(concept_ids[1:], start=1):
        fake_gemini["questions"] = [
            {**q, "prompt": q["prompt"].replace("(item", f"(set {i} item")} for q in _fake_questions()]
        assert client.post(f"{API}/knowledge-graph/concept/{cid}/ai/questions", json={},
                           headers=headers["teacher"]).status_code == 201

    cov = client.get(f"{API}/knowledge-graph/chapter/{ch_id}/coverage", headers=headers["teacher"]).json()
    assert cov["usable_test_questions"] == 5 + 6 * 3 and cov["uses_placeholders"] is False

    # A student's test on this chapter is now made of real questions only.
    r = client.get(f"{API}/diagnostic/generate", params={"chapter_id": ch_id}, headers=headers["student"])
    assert r.status_code == 200, r.text
    qs = r.json()["questions"]
    assert len(qs) == 20 and all(q["id"].startswith("q_ai_") for q in qs)
    assert all("What is" in q["prompt"] for q in qs)

    # Practice questions never appear in a test, and can be answered on the practice page.
    prac = next(q for q in saved if q["use"] == "practice")
    right = next(o["id"] for o in prac["options"] if o["is_correct"])
    r = client.post(f"{API}/practice/attempt", headers=headers["student"],
                    json={"question_id": prac["id"], "selected_option_id": right, "concept_id": concept_ids[0], "module_id": "m1"})
    assert r.status_code == 200, r.text
    test_q = next(q for q in saved if q["use"] == "test")
    r = client.post(f"{API}/practice/attempt", headers=headers["student"], json={
        "question_id": test_q["id"], "selected_option_id": test_q["options"][0]["id"], "concept_id": concept_ids[0], "module_id": "m1"})
    assert r.status_code in (404, 409)


def test_unchecked_ai_questions_wait_for_a_teacher(client, headers, fake_gemini):
    ch_id, prefix = _new_chapter(client, headers)
    cid = f"{prefix}-01"
    fake_gemini["check"] = False
    r = client.post(f"{API}/knowledge-graph/concept/{cid}/ai/questions", json={}, headers=headers["teacher"])
    assert r.status_code == 201, r.text
    saved = r.json()["questions"]
    assert saved and all(q["status"] == "needs_revision" and not q["in_use"] for q in saved)

    # Unchecked questions are never used, and there are no filler questions: no test can be built yet.
    r = client.get(f"{API}/diagnostic/generate", params={"chapter_id": ch_id}, headers=headers["student"])
    assert r.status_code == 409

    # Approve, edit, then delete one.
    q = next(x for x in saved if x["use"] == "test")
    r = client.post(f"{API}/knowledge-graph/question/{q['id']}/status", json={"status": "verified", "bloom_level": "apply", "learning_objective": "Multiply factors"},
                    headers=headers["teacher"])
    assert r.status_code == 200 and r.json()["question"]["in_use"]
    edit = {"concept_id": cid, "bloom_level": "remember", "learning_objective": "Recall multiplication facts", "title": "Edited", "prompt": "What is 6 x 7?", "difficulty": "easy",
            "category": "basic_understanding", "solution_steps": ["6 x 7 = 42"],
            "options": [{"id": "a", "key": "A", "text": "42", "is_correct": True},
                        {"id": "b", "key": "B", "text": "13"}, {"id": "c", "key": "C", "text": "36"}]}
    r = client.put(f"{API}/knowledge-graph/question/{q['id']}", json=edit, headers=headers["teacher"])
    assert r.status_code == 200, r.text
    listed = client.get(f"{API}/knowledge-graph/questions", params={"concept_id": cid}, headers=headers["teacher"]).json()
    mine = next(x for x in listed if x["id"] == q["id"])
    assert mine["prompt"] == "What is 6 x 7?" and mine["status"] == "verified" and len(mine["options"]) == 3
    assert client.put(f"{API}/knowledge-graph/question/{q['id']}", json=edit, headers=headers["student"]).status_code == 403
    assert client.delete(f"{API}/knowledge-graph/question/{q['id']}", headers=headers["teacher"]).status_code == 200
    assert client.delete(f"{API}/knowledge-graph/question/{q['id']}", headers=headers["teacher"]).status_code == 404


def test_ai_unavailable_is_reported_cleanly(client, headers, monkeypatch):
    ch_id, prefix = _new_chapter(client, headers)
    monkeypatch.setattr(gemini_service, "_generate", lambda *a, **k: None)
    r = client.post(f"{API}/knowledge-graph/concept/{prefix}-01/ai/questions", json={}, headers=headers["teacher"])
    assert r.status_code == 503 and "not available" in r.json()["detail"]
    r = client.post(f"{API}/knowledge-graph/chapter/{ch_id}/ai/concepts", json={}, headers=headers["teacher"])
    assert r.status_code == 503


def test_malformed_ai_questions_are_dropped():
    assert ai_content._valid_item({"prompt": "What is 2 + 2 exactly?", "options": [
        {"text": "4", "is_correct": True}, {"text": "4 ", "is_correct": False},
        {"text": "5", "is_correct": False}, {"text": "6", "is_correct": False}]}) is None  # duplicate option
    assert ai_content._valid_item({"prompt": "What is 2 + 2 exactly?", "options": [
        {"text": "4", "is_correct": True}, {"text": "3", "is_correct": True},
        {"text": "5", "is_correct": False}, {"text": "6", "is_correct": False}]}) is None  # two correct


def test_chapter_edit_and_delete(client, headers):
    ch_id, prefix = _new_chapter(client, headers)
    r = client.put(f"{API}/curriculum/chapter/{ch_id}", json={"name": "Ratios"}, headers=headers["teacher"])
    assert r.status_code == 200 and r.json()["chapter"]["name"] == "Ratios"
    assert client.delete(f"{API}/curriculum/chapter/{ch_id}", headers=headers["student"]).status_code == 403
    r = client.delete(f"{API}/curriculum/chapter/{ch_id}", headers=headers["teacher"])
    assert r.status_code == 200 and r.json()["removed_concepts"] == 1
    assert client.get(f"{API}/knowledge-graph/chapter/{ch_id}", headers=headers["teacher"]).status_code == 404
    # A chapter students were tested on is protected.
    ch_id, prefix = _new_chapter(client, headers)
    _add_teacher_questions(client, headers, f"{prefix}-01", 8)
    assert _take_test(client, headers["student"], ch_id).status_code == 200
    assert client.delete(f"{API}/curriculum/chapter/{ch_id}", headers=headers["teacher"]).status_code == 409


def test_staff_trial_runs_stay_out_of_class_data(client, headers):
    h = headers["teacher"]
    before = client.get(f"{API}/teacher/analytics", headers=h).json()
    queue_before = client.get(f"{API}/moderator/queue", headers=h).json()

    r = _take_test(client, h, "CH07_FRC")
    assert r.status_code == 200, r.text
    assert r.json()["moderator_status"] == "AUTO_DISPATCHED"

    assert client.get(f"{API}/teacher/analytics", headers=h).json() == before
    assert client.get(f"{API}/moderator/queue", headers=h).json() == queue_before


def test_sample_questions_load_as_drafts_and_wait_for_approval(client, headers, monkeypatch, tmp_path):
    from app.core.config import settings
    from scripts import load_sample_questions as loader

    ch_id, prefix = _new_chapter(client, headers)
    cid = f"{prefix}-01"
    lines = [json.dumps({
        "c": cid, "u": "p" if i >= 8 else "t", "d": ["easy", "medium", "hard", "advanced"][i % 4],
        "k": "concept_application", "q": f"What is {i + 2} x 9? (sample {prefix})",
        "o": [str((i + 2) * 9), str(i + 11), str((i + 2) * 9 + 9), str((i + 2) * 9 - 1)],
        "m": ["F", "C", "C"], "w": ["added", "one group too many", "slip"], "s": ["Multiply."],
    }) for i in range(12)]
    lines.append(json.dumps({"c": cid, "u": "t", "d": "easy", "q": "Broken question?", "o": ["1", "1", "2", "3"]}))
    (tmp_path / "x.jsonl").write_text("\n".join(lines))

    def run(*flags):
        monkeypatch.setattr("sys.argv", ["load", "--dir", str(tmp_path), *flags])
        return loader.main()

    assert run() == 1  # the broken line is reported, the 12 good ones are loaded
    assert run() == 1  # re-running adds nothing
    listed = client.get(f"{API}/knowledge-graph/questions", params={"concept_id": cid}, headers=headers["teacher"]).json()
    assert len(listed) == 12 and all(q["status"] == "draft" and q["source"] == "sample" for q in listed)

    monkeypatch.setattr(settings, "AI_QUESTIONS_REQUIRE_REVIEW", True)
    # Only drafts exist for this chapter, and drafts wait for a teacher: no fair test can be built yet,
    # and the student is told so (there are no filler questions to pad it with).
    r = client.get(f"{API}/diagnostic/generate", params={"chapter_id": ch_id}, headers=headers["student"])
    assert r.status_code == 409 and "enough checked questions" in r.json()["detail"]

    assert client.post(f"{API}/knowledge-graph/chapter/{ch_id}/questions/approve-drafts",
                       headers=headers["student"]).status_code == 403
    r = client.post(f"{API}/knowledge-graph/chapter/{ch_id}/questions/approve-drafts", headers=headers["teacher"])
    assert r.status_code == 200 and r.json()["approved"] == 0  # proposed tags need individual confirmation
    for item in listed:
        decision = {"status": "verified", "bloom_level": "apply", "learning_objective": "Multiply by nine"}
        response = client.post(f"{API}/knowledge-graph/question/{item['id']}/status", json=decision, headers=headers["teacher"])
        assert response.status_code == 200, response.text
    gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": ch_id}, headers=headers["student"]).json()
    # The 8 approved test questions are the whole test: real questions only, nothing filled in.
    assert len(gen["questions"]) == 8 and all(q["id"].startswith("q_smp_") for q in gen["questions"])

    assert run("--remove") == 0
    assert client.get(f"{API}/knowledge-graph/questions", params={"concept_id": cid}, headers=headers["teacher"]).json() == []
    load_sample_bank()  # --remove deletes every sample question; later tests need the real bank back


@pytest.mark.parametrize("texts, valid", [
    (["-3", "3", "-5", "5"], True),
    (["\u22123", "+3", "0", "1"], True),
    (["3.5", "35", "0.35", "350"], True),
    (["x + 1", "x - 1", "x", "1"], True),
    (["1 1/2", "11/2", "1/2", "2"], True),
    (["\u22123", "-3", "0", "1"], False),
    (["Zero", "zero.", "One", "Two"], False),
])
def test_options_differing_only_by_sign_or_point_are_not_duplicates(texts, valid):
    item = {"prompt": "Which value is the correct answer?", "solution_steps": ["Solve."],
            "options": [{"text": x, "is_correct": i == 0, "why": "w"} for i, x in enumerate(texts)]}
    assert (ai_content._valid_item(item) is not None) is valid


@pytest.mark.parametrize("prompt, texts, valid", [
    ("Calculate: 5/6 - 1/3", ["1/2", "4/3", "3/6", "4/6"], False),  # 3/6 is also right
    ("What is 0.25 + 0.25?", ["0.5", "1/2", "0.05", "5"], False),
    ("Write 7030542 with commas (Indian system).", ["70,30,542", "7030542", "703,05,42", "7,03,0542"], False),
    ("What is the standard form of -18/45?", ["-2/5", "-6/15", "2/5", "-5/2"], True),  # about the form: allowed
    ("Simplify 18/24 to lowest terms.", ["3/4", "9/12", "6/8", "2/3"], True),
    ("What is 3 x 4?", ["12", "7", "34", "1"], True),
    ("Which is bigger?", ["5 cm", "5 m", "50 mm", "0.5 m"], True),  # same number, different units
])
def test_options_that_are_the_same_answer_are_refused(prompt, texts, valid):
    from app.services.answer_check import equivalent_options_problem

    assert (equivalent_options_problem(prompt, texts) is None) is valid
    item = {"prompt": prompt, "solution_steps": ["Solve."],
            "options": [{"text": x, "is_correct": i == 0, "why": "w"} for i, x in enumerate(texts)]}
    assert (ai_content._valid_item(item) is not None) is valid


def test_every_built_in_question_has_one_right_answer():
    """Hand-written seed questions and the whole sample bank: no two options may be the same answer."""
    import glob

    from app.data.seed_data import LEARNING_MODULES_DB, QUESTIONS_DB, REASSESSMENT_QUESTIONS_DB
    from app.services.answer_check import equivalent_options_problem

    seed = [*QUESTIONS_DB.values(), *REASSESSMENT_QUESTIONS_DB.values(),
            *(q for m in LEARNING_MODULES_DB.values() for q in m.practice_questions)]
    for q in seed:
        assert sum(o.is_correct for o in q.options) == 1, q.id
        assert equivalent_options_problem(q.prompt, [o.text for o in q.options]) is None, q.id
    for path in glob.glob("app/data/sample_questions/*.jsonl"):
        for n, line in enumerate(open(path, encoding="utf-8"), start=1):
            raw = json.loads(line)
            assert equivalent_options_problem(raw["q"], raw["o"]) is None, f"{path}:{n}"


def test_teachers_cannot_save_a_question_with_two_right_answers(client, headers):
    body = {"concept_id": "FRC-01", "title": "Subtract", "prompt": "Calculate: 5/6 - 1/3", "difficulty": "easy",
            "category": "basic_understanding", "solution_steps": ["5/6 - 2/6 = 3/6 = 1/2"],
            "options": [{"id": "a", "key": "A", "text": "1/2", "is_correct": True}, {"id": "b", "key": "B", "text": "3/6"},
                        {"id": "c", "key": "C", "text": "4/3"}, {"id": "d", "key": "D", "text": "4/6"}]}
    r = client.post(f"{API}/knowledge-graph/question/create", json=body, headers=headers["teacher"])
    assert r.status_code == 422 and "same answer" in r.json()["detail"]


def test_staff_can_list_a_whole_chapters_questions_for_review(client, headers):
    r = client.get(f"{API}/knowledge-graph/questions", params={"chapter_id": "CH01_PAT"}, headers=headers["teacher"])
    assert r.status_code == 200, r.text
    questions = r.json()
    assert questions and all(q["concept_id"].startswith("PAT-") for q in questions)
    assert {"status", "options", "prompt"} <= set(questions[0])
    assert client.get(f"{API}/knowledge-graph/questions", params={"chapter_id": "NOPE"}, headers=headers["teacher"]).status_code == 404
    assert client.get(f"{API}/knowledge-graph/questions", params={"chapter_id": "CH01_PAT"}, headers=headers["student"]).status_code == 403
