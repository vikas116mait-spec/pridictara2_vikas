from tests.conftest import API, full_question

ANSWER_FIELDS = {"is_correct", "correct_option_id", "rationale", "error_category", "error_code", "solution_steps"}


def _wrong_option(q):
    return next(o for o in q["options"] if not o["is_correct"])


def _right_option(q):
    return next(o for o in q["options"] if o["is_correct"])


def _assert_no_answers(questions):
    for q in questions:
        assert not ANSWER_FIELDS & set(q), q.keys()
        for o in q["options"]:
            assert set(o) == {"id", "key", "text"}


def test_student_question_payloads_hide_answers(client, headers):
    _assert_no_answers(client.get(f"{API}/questions", headers=headers["student"]).json())
    _assert_no_answers(client.get(f"{API}/reassessment/questions", headers=headers["student"]).json())
    gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": "CH01_PAT"}, headers=headers["student"]).json()
    _assert_no_answers(gen["questions"])
    # Students cannot opt in to answers.
    _assert_no_answers(client.get(f"{API}/questions", params={"include_answers": True}, headers=headers["student"]).json())
    catalog = client.get(f"{API}/modules/catalog", headers=headers["student"]).json()
    for m in catalog["modules"]:
        _assert_no_answers(m["practice_questions"])


def test_staff_can_see_answers(client, headers):
    qs = full_question(client, headers)
    assert all(q["correct_option_id"] for q in qs)


def test_forged_is_correct_is_ignored(client, headers):
    qs = full_question(client, headers)
    evidence = [
        {"question_id": q["id"], "selected_option_id": _wrong_option(q)["id"], "time_spent_seconds": 30,
         "is_correct": True, "concept_id": "something_else"}
        for q in qs
    ]
    r = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers["student2"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evidence_summary"]["correct_answers"] == 0
    assert all(not g["is_correct"] for g in body["graded_items"])
    # concept ids come from the question bank, not the client
    assert {g["concept_id"] for g in body["graded_items"]} <= {q["concept_id"] for q in qs}


def test_correct_answers_score_correctly(client, headers):
    qs = full_question(client, headers)
    evidence = [{"question_id": q["id"], "selected_option_id": _right_option(q)["id"], "time_spent_seconds": 30} for q in qs]
    body = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers["student2"]).json()
    assert body["evidence_summary"]["correct_answers"] == len(qs)
    assert body["weak_concepts"] == []


def test_invalid_submissions(client, headers):
    qs = full_question(client, headers)
    q = qs[0]
    bad_option = [{"question_id": q["id"], "selected_option_id": "not-an-option", "time_spent_seconds": 5}]
    assert client.post(f"{API}/pipeline/evaluate", json={"evidence_list": bad_option}, headers=headers["student"]).status_code == 422

    unknown_q = [{"question_id": "nope", "selected_option_id": "x", "time_spent_seconds": 5}]
    # No running test contains this question, so there is nothing to grade it against.
    assert client.post(f"{API}/pipeline/evaluate", json={"evidence_list": unknown_q}, headers=headers["student"]).status_code == 409

    dup = [{"question_id": q["id"], "selected_option_id": _right_option(q)["id"], "time_spent_seconds": 5}] * 2
    assert client.post(f"{API}/pipeline/evaluate", json={"evidence_list": dup}, headers=headers["student"]).status_code == 422

    assert client.post(f"{API}/pipeline/evaluate", json={"evidence_list": []}, headers=headers["student"]).status_code == 422

    negative = [{"question_id": q["id"], "selected_option_id": _right_option(q)["id"], "time_spent_seconds": -1}]
    assert client.post(f"{API}/pipeline/evaluate", json={"evidence_list": negative}, headers=headers["student"]).status_code == 422


def _generate_session(client, headers, role="student", **params):
    params.setdefault("chapter_id", "CH02_LIN")
    student_view = client.get(f"{API}/diagnostic/generate", params=params, headers=headers[role]).json()
    return student_view


def _answer_key_for_session(session_id):
    from app.core.database import SessionLocal
    from app.models.db_models import AssessmentSessionDB

    db = SessionLocal()
    session = db.query(AssessmentSessionDB).filter_by(id=session_id).first()
    key = {q["id"]: q for q in session.questions}
    db.close()
    return key


def test_generated_diagnostic_is_graded_from_session(client, headers, tokens):
    gen = _generate_session(client, headers)
    assert gen["total_questions"] == 20
    key = _answer_key_for_session(gen["session_id"])
    evidence = [
        {"question_id": q["id"], "selected_option_id": _right_option(key[q["id"]])["id"], "time_spent_seconds": 40}
        for q in gen["questions"]
    ]
    r = client.post(
        f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": evidence}, headers=headers["student"]
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["evidence_summary"]["correct_answers"] == 20
    assert body["student_id"] == tokens["student"]["id"]
    assert body["report_id"] and body["attempt_id"]

    # A session can only be submitted once.
    again = client.post(
        f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": evidence}, headers=headers["student"]
    )
    assert again.status_code == 409


def test_legacy_client_without_session_id_is_matched_to_open_session(client, headers):
    gen = _generate_session(client, headers, chapter_id="CH03_NUM")
    key = _answer_key_for_session(gen["session_id"])
    evidence = [
        {"question_id": q["id"], "selected_option_id": _wrong_option(key[q["id"]])["id"], "time_spent_seconds": 40}
        for q in gen["questions"]
    ]
    r = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers["student"])
    assert r.status_code == 200, r.text
    assert r.json()["session_id"] == gen["session_id"]
    assert r.json()["evidence_summary"]["correct_answers"] == 0


def test_cannot_submit_someone_elses_session(client, headers):
    gen = _generate_session(client, headers, role="student2")
    q = gen["questions"][0]
    r = client.post(
        f"{API}/pipeline/evaluate",
        json={"session_id": gen["session_id"],
              "evidence_list": [{"question_id": q["id"], "selected_option_id": q["options"][0]["id"], "time_spent_seconds": 3}]},
        headers=headers["student"],
    )
    assert r.status_code == 404


def test_student_response_hides_staff_reports_and_ignores_override(client, headers):
    qs = full_question(client, headers)
    evidence = [{"question_id": q["id"], "selected_option_id": _wrong_option(q)["id"], "time_spent_seconds": 30} for q in qs]
    body = client.post(
        f"{API}/pipeline/evaluate", json={"evidence_list": evidence, "moderator_override": False}, headers=headers["student"]
    ).json()
    # Pending teacher review: no narrative text for the student yet.
    assert body["reports"]["student_report"] == ""
    assert body["reports"]["teacher_report"] == ""
    assert body["reports"]["admin_summary"] == ""
    assert body["reports"]["parent_report"] == ""
    assert body["moderator_status"] == "PENDING_REVIEW"


def test_weak_concepts_are_ids_and_report_has_real_grade_subject(client, headers):
    qs = full_question(client, headers)
    evidence = [{"question_id": q["id"], "selected_option_id": _wrong_option(q)["id"], "time_spent_seconds": 30} for q in qs]
    body = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence, "subject": "Mathematics", "grade_level": 6},
                       headers=headers["student"]).json()
    seed_ids = {q["concept_id"] for q in qs}
    assert body["weak_concepts"] and set(body["weak_concepts"]) <= seed_ids
    assert len(body["weak_concept_names"]) == len(body["weak_concepts"])
    assert set(body["prerequisite_gaps"]) <= set(body["weak_concepts"])

    report = client.get(f"{API}/report/{body['report_id']}", headers=headers["teacher"]).json()
    assert report["grade_level"] == 6
    assert report["subject"] == "Mathematics"
    assert report["teacher_report"]


def test_ocr_without_credentials_is_not_faked(client, headers):
    r = client.post(f"{API}/ocr/mathpix", json={"image_base64": "aGVsbG8="}, headers=headers["student"])
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "not_configured"
    assert body["text"] == "" and body["results"] == []
    # New path, several images in one request.
    r2 = client.post(f"{API}/ocr/rough-work", json={"images": [{"question_id": "q1", "data": "aGVsbG8="}]}, headers=headers["student"])
    assert r2.status_code == 200 and r2.json()["status"] == "not_configured"


def test_correct_answer_position_is_not_predictable(client, headers):
    """Regression: options used to be rotated so the answer to question N was always option N % 4."""
    positions = set()
    for _ in range(3):
        gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": "CH01_PAT"}, headers=headers["student2"]).json()
        key = _answer_key_for_session(gen["session_id"])
        for q in gen["questions"]:
            assert [o["key"] for o in q["options"]] == ["A", "B", "C", "D"][: len(q["options"])]
            right = _right_option(key[q["id"]])["id"]
            positions.add((q["id"][-3:], [o["id"] for o in q["options"]].index(right)))
    # The answer to the same question lands in different positions across deliveries.
    per_question = {}
    for qid, pos in positions:
        per_question.setdefault(qid, set()).add(pos)
    assert any(len(p) > 1 for p in per_question.values())
    # And the index-to-position pattern is gone: answers are not simply (index % 4).
    seq_guess = sum(1 for qid, pos in positions if pos == (int(qid.split("_")[-1]) - 1) % 4)
    assert seq_guess < len(positions)
