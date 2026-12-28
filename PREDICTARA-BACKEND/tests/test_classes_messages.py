"""Classes, assignments and parent messages (WhatsApp delivery is coded but off)."""

import uuid

import pytest

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.db_models import SchoolDB, UserDB
from tests.conftest import API, login


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _student(client, name="Class Student"):
    r = client.post(f"{API}/auth/register", json={"email": f"cs_{uuid.uuid4().hex[:8]}@example.com",
                                                     "password": "a-good-passphrase", "full_name": name,
                                                     "school_code": "DEMO_SCH_01"})
    assert r.status_code == 201, r.text
    return r.json()["id"], _h(r.json()["token"])


def _account(client, headers, role, name):
    email = f"{role.lower()}_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(f"{API}/auth/user/create", headers=headers["admin"],
                    json={"email": email, "full_name": name, "password": "a-good-passphrase", "role": role})
    assert r.status_code == 201, r.text
    tok = login(client, email, "a-good-passphrase")
    return tok["id"], _h(tok["token"])


@pytest.fixture(scope="module")
def setup(client, headers):
    teacher_id, teacher = _account(client, headers, "TEACHER", "Ms Class Teacher")
    _, other_teacher = _account(client, headers, "TEACHER", "Mr Other Teacher")
    parent_id, parent = _account(client, headers, "PARENT", "Asha Parent")
    s1, s1h = _student(client, "Aarav Kumar")
    s2, s2h = _student(client, "Diya Shah")
    r = client.post(f"{API}/auth/parent-links", headers=headers["admin"], json={"parent_id": parent_id, "student_id": s1})
    assert r.status_code in (200, 201), r.text
    r = client.post(f"{API}/classes", headers=headers["admin"], json={"teacher_id": teacher_id, "name": "6-A Maths", "grade_level": 6})
    assert r.status_code == 201, r.text
    klass = r.json()["class"]
    return {"admin": headers["admin"], "teacher_id": teacher_id, "teacher": teacher, "other_teacher": other_teacher, "parent": parent,
            "parent_id": parent_id, "s1": s1, "s1h": s1h, "s2": s2, "s2h": s2h, "class": klass}


# -------------------------------------------------------------
# Classes
# -------------------------------------------------------------
def test_admin_assigns_teacher_and_students_join_with_its_code(client, setup):
    k = setup["class"]
    assert k["teacher_id"] == setup["teacher_id"] and k["can_manage"] and len(k["join_code"]) == 6
    r = client.post(f"{API}/classes/join", headers=setup["s1h"], json={"code": k["join_code"].lower()})
    assert r.status_code == 200, r.text
    assert r.json()["class"]["join_code"] is None  # students don't get the code back
    assert client.post(f"{API}/classes/join", headers=setup["s1h"], json={"code": k["join_code"]}).status_code == 200
    assert client.post(f"{API}/classes/join", headers=setup["s1h"], json={"code": "ZZZZZZ"}).status_code == 404
    mine = client.get(f"{API}/classes", headers=setup["s1h"]).json()["classes"]
    assert [c["id"] for c in mine] == [k["id"]]


def test_admin_adds_students_and_teacher_sees_the_roster(client, setup):
    k = setup["class"]
    candidates = {c["id"] for c in client.get(f"{API}/classes/{k['id']}/candidates", headers=setup["admin"]).json()["students"]}
    assert setup["s2"] in candidates and setup["s1"] not in candidates  # Aarav already joined with the code
    r = client.post(f"{API}/classes/{k['id']}/students", headers=setup["admin"], json={"student_ids": [setup["s2"], setup["s1"]]})
    assert r.status_code == 200, r.text
    detail = client.get(f"{API}/classes/{k['id']}", headers=setup["teacher"]).json()
    assert {s["full_name"] for s in detail["students"]} == {"Aarav Kumar", "Diya Shah"}
    assert detail["class"]["student_count"] == 2


def test_only_the_class_teacher_or_an_admin_can_change_a_class(client, headers, setup):
    k = setup["class"]
    other = setup["other_teacher"]
    assert client.get(f"{API}/classes/{k['id']}", headers=other).status_code == 404
    assert client.put(f"{API}/classes/{k['id']}", headers=other, json={"name": "Hijacked"}).status_code == 404
    assert client.post(f"{API}/classes/{k['id']}/students", headers=other, json={"student_ids": [setup["s1"]]}).status_code == 403
    assert client.post(f"{API}/classes/{k['id']}/assignments", headers=other, json={"kind": "lesson", "concept_id": "FRC-09"}).status_code == 404
    assert client.put(f"{API}/classes/{k['id']}", headers=headers["admin"], json={"name": "6-A Mathematics"}).status_code == 200
    # A teacher cannot hand a class to someone else; an admin can.
    assert client.put(f"{API}/classes/{k['id']}", headers=setup["teacher"], json={"teacher_id": None}).status_code == 403
    for who in (setup["s1h"], setup["parent"]):
        assert client.post(f"{API}/classes", headers=who, json={"name": "Mine"}).status_code == 403


def test_classes_of_another_school_are_invisible(client, setup):
    db = SessionLocal()
    school = SchoolDB(id=f"sch_{uuid.uuid4().hex[:6]}", name="Far School", code=f"FAR{uuid.uuid4().hex[:4].upper()}")
    db.add(school)
    email = f"far_{uuid.uuid4().hex[:6]}@example.com"
    db.add(UserDB(id=f"usr_{uuid.uuid4().hex[:10]}", email=email, full_name="Far Teacher", role="TEACHER",
                  school_id=school.id, password_hash=hash_password("far-pass-1234")))
    db.commit()
    school_code = school.code
    db.close()
    far = _h(login(client, email, "far-pass-1234")["token"])
    k = setup["class"]
    assert all(c["id"] != k["id"] for c in client.get(f"{API}/classes", headers=far).json()["classes"])
    assert client.get(f"{API}/classes/{k['id']}", headers=far).status_code == 404
    assert client.get(f"{API}/teacher/analytics", headers=far, params={"class_id": k["id"]}).status_code == 404
    assert client.get(f"{API}/messages/thread/{setup['s1']}", headers=far).status_code == 404
    # A student of another school can't join with the code either.
    r = client.post(f"{API}/auth/register", json={"email": f"fs_{uuid.uuid4().hex[:6]}@example.com", "password": "a-good-passphrase",
                                                     "full_name": "F", "school_code": school_code})
    assert client.post(f"{API}/classes/join", headers=_h(r.json()["token"]), json={"code": k["join_code"]}).status_code == 404


def test_teacher_views_can_be_limited_to_one_class(client, setup):
    k = setup["class"]
    for path in ("/teacher/analytics", "/moderator/queue", "/analytics/class/heatmap", "/analytics/class/trends", "/teacher/weekly-report"):
        r = client.get(f"{API}{path}", headers=setup["teacher"], params={"class_id": k["id"]})
        assert r.status_code == 200, (path, r.text)
    queue = client.get(f"{API}/moderator/queue", headers=setup["teacher"], params={"class_id": k["id"]}).json()
    assert all(item["student_id"] in (setup["s1"], setup["s2"]) for item in queue)


# -------------------------------------------------------------
# Assignments
# -------------------------------------------------------------
def test_assignments_track_what_each_student_actually_did(client, setup):
    k = setup["class"]
    r = client.post(f"{API}/classes/{k['id']}/assignments", headers=setup["teacher"],
                    json={"kind": "skill_check", "chapter_id": "CH07_FRC", "due_at": "2099-01-31T10:00:00Z", "note": "Before Friday"})
    assert r.status_code == 201, r.text
    a = r.json()["assignment"]
    assert a["title"].startswith("Skill check: Ch 7") and a["done"] == 0 and a["students"] == 2

    mine = client.get(f"{API}/student/assignments", headers=setup["s1h"]).json()["assignments"]
    assert mine[0]["id"] == a["id"] and mine[0]["status"] == "not_started" and mine[0]["class_name"] and mine[0]["grade_level"] == 6

    # Aarav takes the skill check on that chapter.
    gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": "CH07_FRC"}, headers=setup["s1h"]).json()
    evidence = [{"question_id": q["id"], "selected_option_id": q["options"][0]["id"], "time_spent_seconds": 20} for q in gen["questions"]]
    r = client.post(f"{API}/pipeline/evaluate", headers=setup["s1h"], json={"student_id": "x", "session_id": gen["session_id"], "evidence_list": evidence})
    assert r.status_code == 200, r.text

    assert client.get(f"{API}/student/assignments", headers=setup["s1h"]).json()["assignments"][-1]["status"] == "done"
    detail = client.get(f"{API}/classes/{k['id']}", headers=setup["teacher"]).json()
    row = next(x for x in detail["assignments"] if x["id"] == a["id"])
    assert row["done"] == 1 and row["by_student"] == {setup["s1"]: "done", setup["s2"]: "not_started"}


def test_lesson_assignments_and_bad_input(client, setup):
    k = setup["class"]
    url = f"{API}/classes/{k['id']}/assignments"
    assert client.post(url, headers=setup["teacher"], json={"kind": "lesson"}).status_code == 422
    assert client.post(url, headers=setup["teacher"], json={"kind": "lesson", "concept_id": "NOPE-99"}).status_code == 422
    assert client.post(url, headers=setup["teacher"], json={"kind": "skill_check", "chapter_id": "CH07_FRC",
                                                             "due_at": "2001-01-01T00:00:00Z"}).status_code == 422
    r = client.post(url, headers=setup["teacher"], json={"kind": "lesson", "concept_id": "PAT-01"})
    assert r.status_code == 201 and r.json()["assignment"]["title"].startswith("Lesson: ")
    lesson = r.json()["assignment"]
    client.post(f"{API}/modules/complete", headers=setup["s2h"], json={"module_id": "mod_PAT-01", "concept_id": "PAT-01",
                                                                        "status": "completed", "progress_percent": 100})
    statuses = {x["id"]: x["status"] for x in client.get(f"{API}/student/assignments", headers=setup["s2h"]).json()["assignments"]}
    assert statuses[lesson["id"]] == "done"
    assert client.delete(f"{API}/assignments/{lesson['id']}", headers=setup["other_teacher"]).status_code == 404
    assert client.delete(f"{API}/assignments/{lesson['id']}", headers=setup["teacher"]).status_code == 200


# -------------------------------------------------------------
# Messages
# -------------------------------------------------------------
def test_teacher_and_parent_talk_about_a_child(client, setup):
    s1 = setup["s1"]
    r = client.post(f"{API}/messages/thread/{s1}", headers=setup["teacher"], json={"body": "Aarav did well in class today."})
    assert r.status_code == 201, r.text
    assert r.json()["message"]["delivery"] == {"whatsapp": "off"}  # WhatsApp is on hold

    threads = client.get(f"{API}/messages/threads", headers=setup["parent"]).json()
    assert threads["unread_total"] == 1 and threads["threads"][0]["student_name"] == "Aarav Kumar"
    thread = client.get(f"{API}/messages/thread/{s1}", headers=setup["parent"]).json()
    assert thread["messages"][-1]["body"] == "Aarav did well in class today."
    assert client.get(f"{API}/messages/unread", headers=setup["parent"]).json()["unread"] == 0  # opening it marks it read

    r = client.post(f"{API}/messages/thread/{s1}", headers=setup["parent"], json={"body": "Thank you! He enjoys it."})
    assert r.status_code == 201 and r.json()["message"]["kind"] == "reply" and r.json()["message"]["delivery"] == {}
    assert client.get(f"{API}/messages/unread", headers=setup["teacher"]).json()["unread"] >= 1


def test_who_can_read_a_conversation(client, setup):
    # The parent of Aarav can't open Diya's conversation; students don't see parent conversations at all.
    assert client.get(f"{API}/messages/thread/{setup['s2']}", headers=setup["parent"]).status_code == 404
    assert client.post(f"{API}/messages/thread/{setup['s2']}", headers=setup["parent"], json={"body": "hi"}).status_code == 404
    assert client.get(f"{API}/messages/thread/{setup['s1']}", headers=setup["s1h"]).status_code == 404
    assert client.get(f"{API}/messages/threads", headers=setup["s1h"]).json()["threads"] == []
    assert client.post(f"{API}/messages/thread/{setup['s1']}", headers=setup["teacher"], json={"body": "   "}).status_code == 422


def test_class_message_and_progress_updates(client, setup):
    k = setup["class"]
    r = client.post(f"{API}/messages/class/{k['id']}", headers=setup["teacher"], json={"body": "Parent meeting on Saturday at 10."})
    assert r.status_code == 201 and r.json()["sent"] == 2
    assert "1 with a parent account linked" in r.json()["message"]
    client.post(f"{API}/classes/{k['id']}/assignments", headers=setup["teacher"],
                json={"kind": "lesson", "concept_id": "PAT-02", "due_at": "2099-02-01T10:00:00Z"})
    r = client.post(f"{API}/messages/progress", headers=setup["teacher"], json={"student_id": setup["s1"]})
    assert r.status_code == 201, r.text
    preview = r.json()["preview"]
    assert preview.startswith("This week Aarav") or preview.startswith("Aarav did not practise")
    assert "Still to do: Lesson: " in preview and "due 01 Feb" in preview
    r = client.post(f"{API}/messages/progress", headers=setup["teacher"], json={"class_id": k["id"]})
    assert r.status_code == 201 and r.json()["sent"] == 2
    bodies = [m["body"] for m in client.get(f"{API}/messages/thread/{setup['s1']}", headers=setup["parent"]).json()["messages"]]
    assert "Parent meeting on Saturday at 10." in bodies
    assert client.post(f"{API}/messages/progress", headers=setup["parent"], json={"student_id": setup["s1"]}).status_code == 403


def test_progress_update_never_shows_a_report_waiting_for_teacher_review(client, headers, setup):
    """Parents only see approved reports, so a progress update must not quote one that is still pending."""
    s_id, s_h = _student(client, "Pending Pupil")
    assert client.post(f"{API}/classes/join", headers=s_h, json={"code": setup["class"]["join_code"]}).status_code == 200
    gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": "CH07_FRC"}, headers=s_h).json()
    evidence = [{"question_id": q["id"], "selected_option_id": q["options"][0]["id"], "time_spent_seconds": 20} for q in gen["questions"]]
    report = client.post(f"{API}/pipeline/evaluate", headers=s_h, json={"student_id": "x", "session_id": gen["session_id"],
                                                                         "evidence_list": evidence}).json()
    pending = client.get(f"{API}/report/{report['report_id']}", headers=setup["teacher"]).json()["moderator_status"] == "PENDING_REVIEW"
    text = client.post(f"{API}/messages/progress", headers=setup["teacher"], json={"student_id": s_id}).json()["preview"]
    if pending:
        assert "Latest skill check" not in text


def test_parent_whatsapp_settings_and_delivery_when_switched_on(client, setup, monkeypatch):
    r = client.put(f"{API}/messages/contact", headers=setup["parent"], json={"whatsapp_number": "98765 43210", "whatsapp_opt_in": True})
    assert r.status_code == 200 and r.json()["whatsapp_number"] == "919876543210" and r.json()["whatsapp_live"] is False
    assert client.put(f"{API}/messages/contact", headers=setup["parent"], json={"whatsapp_number": "123", "whatsapp_opt_in": True}).status_code == 422
    assert client.put(f"{API}/messages/contact", headers=setup["teacher"], json={"whatsapp_opt_in": False}).status_code == 403

    # Switch the connection on (with a fake WhatsApp) to prove the code path works for later.
    from app.services import notify

    sent = []
    monkeypatch.setattr(settings, "WHATSAPP_ENABLED", True)
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "test-token")
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "12345")
    monkeypatch.setattr(notify.WhatsAppChannel, "send", lambda self, phone, text: sent.append((phone, text)) or "sent")
    r = client.post(f"{API}/messages/thread/{setup['s1']}", headers=setup["teacher"], json={"body": "Homework is due tomorrow."})
    assert r.status_code == 201
    assert sent == [("919876543210", "Predictara · Aarav Kumar: Homework is due tomorrow.")]
    last = client.get(f"{API}/messages/thread/{setup['s1']}", headers=setup["teacher"]).json()["messages"][-1]
    assert last["delivery"] == {"whatsapp": {setup["parent_id"]: "sent"}}


def test_deleting_a_student_removes_their_class_places_and_messages(client, headers, setup):
    s_id, s_h = _student(client, "Leaving Student")
    k = setup["class"]
    client.post(f"{API}/classes/join", headers=s_h, json={"code": k["join_code"]})
    client.post(f"{API}/messages/thread/{s_id}", headers=setup["teacher"], json={"body": "Hello"})
    assert client.delete(f"{API}/auth/user/{s_id}", headers=headers["admin"]).status_code == 200
    detail = client.get(f"{API}/classes/{k['id']}", headers=setup["teacher"]).json()
    assert all(s["id"] != s_id for s in detail["students"])


def test_deleting_a_class(client, setup):
    r = client.post(f"{API}/classes", headers=setup["admin"], json={"name": "Temp", "teacher_id": setup["teacher_id"]})
    kid = r.json()["class"]["id"]
    client.post(f"{API}/classes/{kid}/assignments", headers=setup["teacher"], json={"kind": "lesson", "concept_id": "PAT-01"})
    assert client.delete(f"{API}/classes/{kid}", headers=setup["other_teacher"]).status_code == 403
    assert client.delete(f"{API}/classes/{kid}", headers=setup["admin"]).status_code == 200
    assert client.get(f"{API}/classes/{kid}", headers=setup["teacher"]).status_code == 404


def test_wrong_class_codes_are_throttled(client, headers, monkeypatch):
    from app.api import classes
    from app.core.rate_limit import SharedSlidingWindowLimiter

    monkeypatch.setattr(classes, "join_code_limiter", SharedSlidingWindowLimiter(f"jc_{uuid.uuid4().hex[:6]}", 2, 3600))
    for code in ("ZZZZZ1", "ZZZZZ2"):
        assert client.post(f"{API}/classes/join", json={"code": code}, headers=headers["student"]).status_code == 404
    r = client.post(f"{API}/classes/join", json={"code": "ZZZZZ3"}, headers=headers["student"])
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
