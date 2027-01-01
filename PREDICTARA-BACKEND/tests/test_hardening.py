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


def test_classic_recovers_exact_report_after_lost_response(client, headers):
    user, h = _new_student(client)
    first = _generate(client, h)
    sid = first["session_id"]
    path = f"{API}/diagnostic/classic/{sid}"
    assert client.get(path, headers=h).json() == {"session_id": sid, "status": "open", "report_id": None}
    payload = {"session_id": sid, "evidence_list": _answers(first)}
    original = client.post(f"{API}/pipeline/evaluate", json=payload, headers=h).json()["report_id"]
    assert client.post(f"{API}/pipeline/evaluate", json=payload, headers=h).status_code == 409

    # A different, newer result must never be opened for the original session.
    other = _generate(client, h, reassessment=True)
    second = client.post(f"{API}/pipeline/evaluate", headers=h, json={
        "session_id": other["session_id"], "evidence_list": _answers(other),
    }).json()["report_id"]
    assert second != original
    for _ in range(2):
        assert client.get(path, headers=h).json() == {"session_id": sid, "status": "submitted", "report_id": original}
    assert client.get(f"{API}/report/{original}", headers=h).status_code == 200
    assert client.get(path, headers=headers["student2"]).status_code == 404
    assert client.get(path).status_code == 401
    assert len(client.get(f"{API}/user/{user['id']}/history", headers=h).json()["attempts"]) == 2


def test_classic_in_progress_and_closed_sessions_have_no_report(client):
    from app.core.database import SessionLocal
    from app.models.db_models import AssessmentSessionDB
    from app.services.sessions import claim_for_submission, release_claim

    _, h = _new_student(client)
    sid = _generate(client, h)["session_id"]
    path = f"{API}/diagnostic/classic/{sid}"
    with SessionLocal() as db:
        claim_for_submission(db, db.get(AssessmentSessionDB, sid))
        assert client.get(path, headers=h).json() == {"session_id": sid, "status": "submitting", "report_id": None}
        release_claim(db, sid)
    assert client.get(path, headers=h).json()["status"] == "open"
    _generate(client, h)
    assert client.get(path, headers=h).json() == {"session_id": sid, "status": "abandoned", "report_id": None}
    assert client.get(f"{API}/diagnostic/classic/missing", headers=h).status_code == 404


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
        # The checkout listener affected every pooled SQLite connection. Discard them all.
        engine.dispose()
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


def test_login_throttle_is_shared_between_server_instances(client):
    """The failure count lives in the database, so another instance (or a restarted one) still sees it."""
    from app.api import auth
    from app.core.config import settings
    from app.core.rate_limit import SharedSlidingWindowLimiter

    email = f"shared_{uuid.uuid4().hex[:6]}@example.com"
    for _ in range(settings.LOGIN_MAX_FAILURES):
        assert client.post(f"{API}/auth/login", json={"email": email, "password": "wrong"}).status_code == 401
    key = f"{email}|testclient"  # the per-account counter is kept per client address
    other_instance = SharedSlidingWindowLimiter("login_email", settings.LOGIN_MAX_FAILURES, settings.LOGIN_WINDOW_SECONDS)
    assert other_instance.is_limited(key) and other_instance.retry_after(key) > 0
    auth.login_email_limiter.reset(key)
    assert not other_instance.is_limited(key)


def test_registration_cannot_pick_a_school_by_its_id(client):
    from app.core.database import SessionLocal
    from app.models.db_models import SchoolDB

    db = SessionLocal()
    school = SchoolDB(id=f"sch_{uuid.uuid4().hex[:6]}", name="Private School", code=f"PRV{uuid.uuid4().hex[:4].upper()}")
    db.add(school)
    db.commit()
    school_id = school.id
    db.close()
    r = client.post(f"{API}/auth/register", json={"email": f"sneak_{uuid.uuid4().hex[:6]}@example.com", "password": "a-good-passphrase",
                                                     "full_name": "S", "school_id": school_id})
    assert r.status_code == 400 and "school code" in r.json()["detail"]


def test_teacher_without_a_school_cannot_see_school_students(client):
    from app.core.database import SessionLocal
    from app.core.security import hash_password
    from app.models.db_models import UserDB

    student, _ = _new_student(client)  # joins DEMO_SCH_01
    db = SessionLocal()
    email = f"loose_teacher_{uuid.uuid4().hex[:6]}@example.com"
    db.add(UserDB(id=f"usr_{uuid.uuid4().hex[:10]}", email=email, full_name="No School", role="TEACHER",
                  school_id=None, password_hash=hash_password("loose-pass-123")))
    db.commit()
    db.close()
    h = {"Authorization": f"Bearer {login(client, email, 'loose-pass-123')['token']}"}
    assert client.get(f"{API}/student/dashboard/{student['id']}", headers=h).status_code == 404
    assert all(item["student_id"] != student["id"] for item in client.get(f"{API}/moderator/queue", headers=h).json())
    # The school admin sees this student in their own school.
    admin_h = {"Authorization": f"Bearer {login(client, DEMO['admin'])['token']}"}
    assert client.get(f"{API}/student/dashboard/{student['id']}", headers=admin_h).status_code == 200


def test_sign_in_remakes_a_hash_made_at_another_cost(client):
    import bcrypt

    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.models.db_models import UserDB

    email = f"cost_{uuid.uuid4().hex[:6]}@example.com"
    assert client.post(f"{API}/auth/register", json={"email": email, "password": "a-good-passphrase", "full_name": "C", "school_code": "DEMO_SCH_01"}).status_code == 201
    prefix = f"$2b${settings.PASSWORD_HASH_ROUNDS:02d}$"
    db = SessionLocal()
    user = db.query(UserDB).filter_by(email=email).one()
    assert user.password_hash.startswith(prefix)
    user.password_hash = bcrypt.hashpw(b"a-good-passphrase", bcrypt.gensalt(rounds=11)).decode()  # an older, costlier hash
    db.commit()
    db.close()

    token = login(client, email, "a-good-passphrase")["token"]
    db = SessionLocal()
    stored = db.query(UserDB).filter_by(email=email).one().password_hash
    db.close()
    assert stored.startswith(prefix)
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    login(client, email, "a-good-passphrase")
    db = SessionLocal()
    assert db.query(UserDB).filter_by(email=email).one().password_hash == stored  # remade once, not every time
    db.close()


def test_guessing_one_account_from_many_addresses_is_capped(client, monkeypatch):
    from app.api import auth
    from app.core.config import settings
    from app.core.rate_limit import SharedSlidingWindowLimiter

    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", True)
    monkeypatch.setattr(auth, "login_account_limiter", SharedSlidingWindowLimiter(f"acct_{uuid.uuid4().hex[:6]}", 3, 3600))
    email = f"many_{uuid.uuid4().hex[:6]}@example.com"
    assert client.post(f"{API}/auth/register", json={"email": email, "password": "right-password", "full_name": "M", "school_code": "DEMO_SCH_01"}).status_code == 201
    for i in range(3):
        r = client.post(f"{API}/auth/login", json={"email": email, "password": "wrong"}, headers={"X-Forwarded-For": f"203.0.113.{i}"})
        assert r.status_code == 401
    # Each address is under its own limit, but the account has had its share: even the right password waits.
    r = client.post(f"{API}/auth/login", json={"email": email, "password": "right-password"}, headers={"X-Forwarded-For": "203.0.113.99"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_the_owner_can_still_sign_in_from_a_known_address_when_the_account_limit_is_full(client, monkeypatch):
    from app.api import auth
    from app.core.config import settings
    from app.core.rate_limit import SharedSlidingWindowLimiter

    monkeypatch.setattr(settings, "TRUST_FORWARDED_FOR", True)
    monkeypatch.setattr(auth, "login_account_limiter", SharedSlidingWindowLimiter(f"acct_{uuid.uuid4().hex[:6]}", 3, 3600))
    email = f"owner_{uuid.uuid4().hex[:6]}@example.com"
    assert client.post(f"{API}/auth/register", json={"email": email, "password": "right-password", "full_name": "O", "school_code": "DEMO_SCH_01"}).status_code == 201
    home = {"X-Forwarded-For": "198.51.100.7"}
    assert client.post(f"{API}/auth/login", json={"email": email, "password": "right-password"}, headers=home).status_code == 200
    for i in range(3):  # a stranger guessing from three other addresses fills the account-wide limit
        r = client.post(f"{API}/auth/login", json={"email": email, "password": "wrong"}, headers={"X-Forwarded-For": f"203.0.113.{i}"})
        assert r.status_code == 401
    elsewhere = client.post(f"{API}/auth/login", json={"email": email, "password": "right-password"}, headers={"X-Forwarded-For": "203.0.113.99"})
    assert elsewhere.status_code == 429
    assert client.post(f"{API}/auth/login", json={"email": email, "password": "right-password"}, headers=home).status_code == 200


def _store_hash(user_id, value):
    from app.core.database import SessionLocal
    from app.models.db_models import UserDB

    db = SessionLocal()
    db.get(UserDB, user_id).password_hash = value
    db.commit()
    db.close()


def test_overlapping_sign_ins_both_get_a_working_token():
    """If another sign-in remade the hash first, this one takes that hash; if the password changed meanwhile, it fails."""
    import bcrypt
    import pytest
    from fastapi import HTTPException

    from app.api.auth import _remake_hash
    from app.core.database import SessionLocal
    from app.core.security import hash_password
    from app.models.db_models import UserDB

    old = bcrypt.hashpw(b"a-good-passphrase", bcrypt.gensalt(rounds=11)).decode()
    db = SessionLocal()
    user = UserDB(id=f"usr_{uuid.uuid4().hex[:12]}", email=f"overlap_{uuid.uuid4().hex[:6]}@example.com", full_name="O",
                  role="STUDENT", password_hash=old, grade_level=6, section="A")
    db.add(user)
    db.commit()
    uid = user.id
    db.close()

    db = SessionLocal()
    user = db.get(UserDB, uid)  # this sign-in has read the old hash ...
    winner = hash_password("a-good-passphrase")
    _store_hash(uid, winner)  # ... and an overlapping one remakes it first
    _remake_hash(db, user, "a-good-passphrase")
    assert user.password_hash == winner  # so the token's fingerprint matches what is stored
    db.close()

    _store_hash(uid, old)
    db = SessionLocal()
    user = db.get(UserDB, uid)
    _store_hash(uid, hash_password("a-new-passphrase"))  # the password was changed meanwhile
    with pytest.raises(HTTPException) as refused:
        _remake_hash(db, user, "a-good-passphrase")
    assert refused.value.status_code == 401
    db.close()


def test_failed_sign_ins_still_clear_out_expired_counters(monkeypatch):
    from datetime import timedelta

    from app.core import rate_limit
    from app.core.database import SessionLocal, utcnow
    from app.models.db_models import LLMCacheDB

    stale = f"stale_{uuid.uuid4().hex}"
    db = SessionLocal()
    db.add(LLMCacheDB(key=stale, purpose="rate_limit", payload={"t": []}, hits=0, expires_at=utcnow() - timedelta(minutes=1)))
    db.commit()
    db.close()
    monkeypatch.setattr(rate_limit, "_now_and_then", lambda now: True)
    limiter = rate_limit.SharedSlidingWindowLimiter(f"clean_{uuid.uuid4().hex[:6]}", 5, 600)
    rate_limit.hit_counters([(limiter, "a"), (limiter, "b")])
    db = SessionLocal()
    assert db.get(LLMCacheDB, stale) is None
    assert db.get(LLMCacheDB, limiter._row_key("a")) is not None
    db.close()


def test_a_clash_between_two_failed_sign_ins_loses_no_counter():
    import time
    from datetime import timedelta

    from sqlalchemy import event, insert

    from app.core import rate_limit
    from app.core.database import SessionLocal, engine, utcnow
    from app.models.db_models import LLMCacheDB

    limiter = rate_limit.SharedSlidingWindowLimiter(f"clash_{uuid.uuid4().hex[:6]}", 5, 600)
    shared_key = limiter._row_key("same-address")
    done = []

    def other_request_first(session, flush_context, instances):
        if not done:  # another failed sign-in creates the same counter just before this one saves
            done.append(1)
            with engine.begin() as conn:
                conn.execute(insert(LLMCacheDB).values(key=shared_key, purpose="rate_limit", payload={"t": [time.time()]},
                                                       hits=0, expires_at=utcnow() + timedelta(minutes=10)))

    event.listen(SessionLocal, "before_flush", other_request_first)
    try:
        rate_limit.hit_counters([(limiter, "same-address"), (limiter, "someone@example.com")])
    finally:
        event.remove(SessionLocal, "before_flush", other_request_first)
    db = SessionLocal()
    assert len(db.get(LLMCacheDB, shared_key).payload["t"]) == 2  # the other request's event and this one
    assert len(db.get(LLMCacheDB, limiter._row_key("someone@example.com")).payload["t"]) == 1  # still in the database
    db.close()
