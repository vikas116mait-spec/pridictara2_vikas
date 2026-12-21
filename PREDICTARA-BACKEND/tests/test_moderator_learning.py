from tests.conftest import API, full_question


def _evaluate(client, headers, role="student", wrong=True):
    qs = full_question(client, headers)
    evidence = [
        {"question_id": q["id"],
         "selected_option_id": next(o for o in q["options"] if o["is_correct"] != wrong)["id"],
         "time_spent_seconds": 25}
        for q in qs
    ]
    r = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers[role])
    assert r.status_code == 200, r.text
    return r.json()


def test_queue_contains_only_real_reports(client, headers):
    body = _evaluate(client, headers)
    queue = client.get(f"{API}/moderator/queue", headers=headers["teacher"]).json()
    ids = {item["id"] for item in queue}
    assert body["report_id"] in ids
    assert not any(i.startswith("rep_demo") for i in ids)
    item = next(i for i in queue if i["id"] == body["report_id"])
    assert item["status"] == "PENDING"
    assert item["grade"] == "Grade 6"
    assert "remaining" in item["sla_remaining"]


def test_approve(client, headers):
    body = _evaluate(client, headers)
    r = client.post(f"{API}/moderator/approve/{body['report_id']}", json={"teacher_remarks": "ok"}, headers=headers["teacher"])
    assert r.status_code == 200 and r.json()["dispatched_at"]
    assert client.post(f"{API}/moderator/approve/missing", json={}, headers=headers["teacher"]).status_code == 404
    assert client.post(f"{API}/moderator/approve/{body['report_id']}", json={}, headers=headers["student"]).status_code == 403


def test_school_setting_controls_moderation(client, headers):
    assert client.post(f"{API}/moderator/settings", json={"moderator_enabled": False}, headers=headers["teacher"]).status_code == 403
    r = client.post(f"{API}/moderator/settings", json={"moderator_enabled": False, "sla_days": 5}, headers=headers["admin"])
    assert r.json() == {"moderator_enabled": False, "sla_days": 5}
    try:
        assert _evaluate(client, headers)["moderator_status"] == "AUTO_DISPATCHED"
    finally:
        client.post(f"{API}/moderator/settings", json={"moderator_enabled": True, "sla_days": 3}, headers=headers["admin"])
    assert _evaluate(client, headers)["moderator_status"] == "PENDING_REVIEW"


def test_reassessment_measures_real_impact(client, headers):
    _evaluate(client, headers, role="student2", wrong=True)
    reass = client.get(f"{API}/reassessment/questions", params={"include_answers": True}, headers=headers["teacher"]).json()
    evidence = [{"question_id": q["id"], "selected_option_id": q["correct_option_id"], "time_spent_seconds": 30} for q in reass]
    body = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence, "is_reassessment": True},
                       headers=headers["student2"]).json()
    assert body["evidence_summary"]["correct_answers"] == len(reass)
    measured = [i for i in body["learning_impact"] if not i["is_projected"]]
    assert measured and all(i["delta"] > 0 for i in measured)


def test_practice_attempt_is_graded_on_server(client, headers):
    catalog = client.get(f"{API}/modules/catalog", params={"concept_ids": "equivalent_fractions"}, headers=headers["student"]).json()
    q = catalog["modules"][0]["practice_questions"][0]
    key = client.get(f"{API}/practice/question/{q['id']}", params={"include_answers": True}, headers=headers["teacher"]).json()
    right = key["correct_option_id"]
    wrong = next(o["id"] for o in q["options"] if o["id"] != right)
    payload = {"module_id": "mod_equivalent_fractions", "concept_id": "x", "question_id": q["id"],
               "selected_option_id": wrong, "is_correct": True}
    first = client.post(f"{API}/practice/attempt", json=payload, headers=headers["student"]).json()
    assert first["is_correct"] is False and first["is_first_attempt"] is True
    # A wrong first try gets a hint and another go, not the answer.
    assert first["can_retry"] is True and first["cue"] and first["correct_option_id"] is None
    assert first["solution_steps"] == []
    second = client.post(f"{API}/practice/attempt", json={**payload, "try_number": 2},
                         headers=headers["student"]).json()
    assert second["is_first_attempt"] is False and second["can_retry"] is False
    assert second["correct_option_id"] == right and second["help_level"] == "after_hint"

    dash = client.get(f"{API}/student/dashboard/{_me(client, headers)}", headers=headers["student"]).json()
    assert dash["practice_stats"]["first_attempt_count"] >= 1


def _me(client, headers):
    return client.get(f"{API}/auth/me", headers=headers["student"]).json()["id"]


def test_module_completion_uses_token_user(client, headers, tokens):
    r = client.post(f"{API}/modules/complete",
                    json={"user_id": tokens["student2"]["id"], "module_id": "mod_fraction_addition",
                          "concept_id": "fraction_addition"},
                    headers=headers["student"])
    assert r.status_code == 200
    mine = client.get(f"{API}/student/dashboard/{tokens['student']['id']}", headers=headers["student"]).json()
    theirs = client.get(f"{API}/student/dashboard/{tokens['student2']['id']}", headers=headers["teacher"]).json()
    # Module ids follow the CIG concept id, whichever id the client sent.
    assert r.json()["module_id"] == "mod_FRC-17"
    assert "mod_FRC-17" in mine["completed_modules"]
    assert "mod_FRC-17" not in theirs["completed_modules"]


def test_interventions(client, headers, tokens):
    r = client.post(f"{API}/teacher/interventions",
                    json={"student_id": tokens["student"]["id"], "concept_id": "equivalent_fractions",
                          "observation": "Struggles with scaling", "teacher_id": "spoofed"},
                    headers=headers["teacher"])
    assert r.status_code == 201
    iv_id = r.json()["intervention_id"]
    rows = client.get(f"{API}/teacher/interventions", params={"student_id": tokens["student"]["id"]}, headers=headers["teacher"]).json()
    row = next(x for x in rows if x["id"] == iv_id)
    assert row["teacher_id"] == tokens["teacher"]["id"] and row["student_name"] == "Alex Johnson"
    upd = client.patch(f"{API}/teacher/interventions/{iv_id}/outcome", params={"mastery_after": 0.8}, headers=headers["teacher"])
    assert upd.json()["mastery_after"] == 0.8
    assert client.patch(f"{API}/teacher/interventions/missing/outcome", params={"mastery_after": 0.8},
                        headers=headers["teacher"]).status_code == 404
    assert client.post(f"{API}/teacher/interventions",
                       json={"student_id": "nobody", "concept_id": "c", "observation": "o"},
                       headers=headers["teacher"]).status_code == 404


def test_teacher_analytics(client, headers):
    _evaluate(client, headers)
    body = client.get(f"{API}/teacher/analytics", params={"subject": "Mathematics"}, headers=headers["teacher"]).json()
    assert body["total_reports"] > 0
    assert body["class_concept_gaps"]
    assert body["students_requiring_intervention"]


def test_practice_feedback_uses_concept_name_for_cig_concepts(client, headers):
    module = client.get(f"{API}/modules/catalog", params={"concept_ids": "PAT-01"}, headers=headers["student"]).json()["modules"][0]
    pq = module["practice_questions"][0]
    qid = pq["id"]
    r = client.post(f"{API}/practice/attempt", json={"module_id": "mod_PAT-01", "concept_id": "PAT-01", "question_id": qid,
                                                     "selected_option_id": pq["options"][0]["id"]}, headers=headers["student"]).json()
    assert "Pat 01" not in " ".join(r["solution_steps"])
    q = client.get(f"{API}/practice/question/{qid}", headers=headers["student"]).json()
    assert q["concept_name"] != "Pat 01"
    # Template practice questions no longer exist: their old ids are simply unknown.
    old = client.post(f"{API}/practice/attempt", json={"module_id": "mod_PAT-02", "concept_id": "PAT-02",
                      "question_id": "prac_PAT-02_easy", "selected_option_id": "prac_PAT-02_easy_a"}, headers=headers["student"])
    assert old.status_code == 404
