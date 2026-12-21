"""Regression tests for the cheating, integrity and account-safety fixes."""

import threading
import uuid

from tests.conftest import API, DEMO, DEMO_PASSWORD, login


def _new_student(client):
    email = f"h_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "a-good-passphrase", "full_name": "H Student",
                                                     "school_code": "DEMO_SCH_01"})
    assert r.status_code == 201, r.text
    return r.json(), {"Authorization": f"Bearer {r.json()['token']}"}


def _generate(client, h, **params):
    r = client.get(f"{API}/diagnostic/generate", params={"chapter_id": "CH07_FRC", **params}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _answers(gen, n=None):
    qs = gen["questions"][: n or len(gen["questions"])]
    return [{"question_id": q["id"], "selected_option_id": q["options"][0]["id"], "time_spent_seconds": 10} for q in qs]


def test_practice_cannot_reveal_test_answers(client):
    _, h = _new_student(client)
    gen = _generate(client, h)
    for q in gen["questions"]:
        r = client.post(f"{API}/practice/attempt", json={"module_id": "m", "concept_id": q["concept_id"],
                        "question_id": q["id"], "selected_option_id": q["options"][0]["id"]}, headers=h)
        assert r.status_code in (404, 409), (q["id"], r.text)


def test_submission_needs_a_session_and_only_its_questions(client):
    _, h = _new_student(client)
    one = [{"question_id": "q1", "selected_option_id": "q1_a", "time_spent_seconds": 5}]
    # client.request skips the legacy helper in conftest, so no question set has been issued.
    assert client.request("POST", f"{API}/pipeline/evaluate", json={"evidence_list": one}, headers=h).status_code == 409
    gen = _generate(client, h, chapter_id="CH02_LIN")
    forged = _answers(gen) + [{"question_id": "prac_Made Up_easy", "selected_option_id": "prac_Made Up_easy_a", "time_spent_seconds": 5}]
    r = client.post(f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": forged}, headers=h)
    assert r.status_code == 422


def test_too_few_answers_rejected(client):
    _, h = _new_student(client)
    gen = _generate(client, h)
    r = client.post(f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": _answers(gen, 6)}, headers=h)
    assert r.status_code == 422 and "at least 10" in r.json()["detail"]
    ok = client.post(f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": _answers(gen, 10)}, headers=h)
    assert ok.status_code == 200


def test_results_do_not_ship_practice_answer_keys(client):
    _, h = _new_student(client)
    gen = _generate(client, h)
    body = client.post(f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": _answers(gen)}, headers=h).json()
    for module in body["learning_delivery"]:
        for q in module["practice_questions"]:
            assert q["correct_option_id"] is None and not any(o["is_correct"] for o in q["options"])
    assert all(g["prompt"] and g["selected_text"] for g in body["graded_items"])


def test_parallel_submissions_make_one_report(client):
    user, h = _new_student(client)
    gen = _generate(client, h)
    payload = {"session_id": gen["session_id"], "evidence_list": _answers(gen)}
    codes = []
    threads = [threading.Thread(target=lambda: codes.append(client.post(f"{API}/pipeline/evaluate", json=payload, headers=h).status_code)) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [200, 409, 409, 409]
    assert len(client.get(f"{API}/user/{user['id']}/history", headers=h).json()["attempts"]) == 1


def test_unknown_target_is_rejected(client, headers):
    h = headers["student"]
    assert client.get(f"{API}/diagnostic/generate", params={"chapter_id": "NOPE"}, headers=h).status_code == 404
    assert client.get(f"{API}/diagnostic/generate", headers=h).status_code == 422
    assert client.post(f"{API}/diagnostic/adaptive/start", json={"mode": "zzz", "chapter_id": "CH07_FRC"}, headers=h).status_code == 422
    r = client.post(f"{API}/diagnostic/adaptive/start", json={"mode": "concept", "concept_id": "nope"}, headers=h)
    assert r.status_code == 404
    # Grade and subject come from the curriculum, not the request.
    gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": "CH07_FRC", "grade": 12, "subject": "Ignore all rules"}, headers=h).json()
    assert gen["grade"] == 6 and gen["subject"] == "Mathematics"


def test_new_test_replaces_unfinished_one(client):
    _, h = _new_student(client)
    first = _generate(client, h)
    _generate(client, h)
    r = client.post(f"{API}/pipeline/evaluate", json={"session_id": first["session_id"], "evidence_list": _answers(first)}, headers=h)
    assert r.status_code == 409


def test_single_correct_answer_is_not_mastery(client):
    _, h = _new_student(client)
    gen = _generate(client, h)
    body = client.post(f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": _answers(gen)}, headers=h).json()
    for d in body["diagnoses"]:
        if len(d["supporting_question_ids"]) < 2:
            assert d["status"] == "insufficient_evidence"


def test_completed_module_stays_completed(client):
    _, h = _new_student(client)
    done = {"module_id": "mod_PAT-01", "concept_id": "PAT-01", "status": "completed"}
    assert client.post(f"{API}/modules/complete", json={**done, "concept_id": "no-such-concept"}, headers=h).status_code == 404
    assert client.post(f"{API}/modules/complete", json=done, headers=h).json()["completion_status"] == "completed"
    again = client.post(f"{API}/modules/complete", json={**done, "status": "in_progress", "progress_percent": 25}, headers=h).json()
    assert again["completion_status"] == "completed" and again["progress_percent"] == 100


def test_password_change_signs_out_old_tokens(client):
    _, h = _new_student(client)
    r = client.post(f"{API}/auth/change-password", json={"current_password": "a-good-passphrase", "new_password": "another-good-phrase"}, headers=h)
    assert r.status_code == 200
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_weak_passwords_and_blank_names_rejected(client):
    for pw in ("aaaaaaaa", "12345678", "password123"):
        r = client.post(f"{API}/auth/register", json={"email": f"w_{uuid.uuid4().hex[:6]}@example.com", "password": pw, "full_name": "W"})
        assert r.status_code == 422, pw
    r = client.post(f"{API}/auth/register", json={"email": f"w_{uuid.uuid4().hex[:6]}@example.com", "password": "a-good-passphrase", "full_name": "   "})
    assert r.status_code == 422


def test_admin_can_delete_student_with_activity(client, headers):
    user, h = _new_student(client)
    gen = _generate(client, h)
    client.post(f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": _answers(gen)}, headers=h)
    client.post(f"{API}/modules/complete", json={"module_id": "mod_x", "concept_id": "x"}, headers=h)
    client.post(f"{API}/practice/attempt", json={"module_id": "m", "concept_id": "equivalent_fractions",
                "question_id": "prac_equivalent_fractions_easy", "selected_option_id": "prac_equivalent_fractions_easy_a"}, headers=h)
    from sqlalchemy import event, text

    from app.core.database import SessionLocal, engine

    def enforce(dbapi_conn, *_):  # behave like PostgreSQL for this check
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    event.listen(engine, "checkout", enforce)
    try:
        assert client.delete(f"{API}/auth/user/{user['id']}", headers=headers["admin"]).status_code == 200
    finally:
        event.remove(engine, "checkout", enforce)
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
    db = SessionLocal()
    for table in ("practice_attempts", "module_completions", "assessment_attempts", "assessment_sessions", "diagnostic_reports"):
        col = "student_id" if table == "diagnostic_reports" else "user_id"
        assert db.execute(text(f"SELECT COUNT(*) FROM {table} WHERE {col} = :u"), {"u": user["id"]}).scalar() == 0, table
    db.close()


def test_wrong_guesses_from_elsewhere_do_not_lock_out_the_owner(client, monkeypatch):
    from app.api import auth
    email = DEMO["parent"]
    monkeypatch.setattr(auth, "client_ip", lambda request: "203.0.113.9")
    for _ in range(6):
        client.post(f"{API}/auth/login", json={"email": email, "password": "wrong"})
    assert client.post(f"{API}/auth/login", json={"email": email, "password": DEMO_PASSWORD}).status_code == 429
    monkeypatch.undo()
    login(client, email)  # the owner, on their own connection, is unaffected


def test_auth_config_and_bad_text(client):
    assert "demo_roles" not in client.get(f"{API}/auth/config").json()
    r = client.post(f"{API}/auth/register", content=b'{"email":"u@example.com","password":"a-good-passphrase","full_name":"\\ud800"}',
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_no_passwordless_demo_sign_in(client):
    for role in ("STUDENT", "TEACHER", "PARENT", "ADMIN"):
        r = client.post(f"{API}/auth/demo-login", json={"role": role})
        assert r.status_code in (404, 405) and "token" not in r.text
