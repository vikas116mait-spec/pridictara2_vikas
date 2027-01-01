"""Platform account setup, tenant boundaries, shared content, and written Bloom evidence."""
import secrets
import uuid

import pytest

from app.core.config import settings
from app.core.database import SessionLocal, utcnow
from app.core.init_db import reserve_owner
from app.models.db_models import UserDB
from tests.conftest import API, login
from tests.test_teacher_workspace import _report

PLATFORM = API + "/platform"
SCHOOLS = PLATFORM + "/schools"
BANK = API + "/knowledge-graph/question"


def auth(token):
    return {"Authorization": "Bearer " + token}


@pytest.fixture(scope="module")
def owner(client):
    code = secrets.token_hex(32)
    password = secrets.token_urlsafe(25)
    with pytest.MonkeyPatch.context() as change:
        change.setattr(settings, "SUPER_ADMIN_SETUP_CODE", code)
        with SessionLocal() as db:
            reserve_owner(db)
            db.commit()
        url = API + "/auth/setup-owner"
        payload = {"setup_code": code, "new_password": password}
        assert client.post(url, json={**payload, "setup_code": code[::-1]}).status_code == 403
        assert client.post(url, json=payload).status_code == 200
        assert client.post(url, json=payload).status_code == 409
        credentials = {"email": settings.SUPER_ADMIN_EMAIL, "password": password}
        # Existing Admin sign-in and the dedicated owner form must both retain the stored role.
        for role in ("ADMIN", "SUPER_ADMIN"):
            result = client.post(API + "/auth/login", json={**credentials, "role": role}).json()
            assert result["role"] == "SUPER_ADMIN" and not result["school_id"]
        return auth(result["token"])


@pytest.fixture(scope="module")
def other(owner, client):
    school = client.post(SCHOOLS, headers=owner, json={"name": "Second school"}).json()
    path = SCHOOLS + "/" + school["id"]
    account = {"email": uuid.uuid4().hex + "@example.org", "full_name": "School Two", "password": secrets.token_urlsafe(20)}
    created = client.post(path + "/admins", headers=owner, json=account)
    assert created.status_code == 201, created.text
    return path, created.json(), account


def test_school_admin_cannot_use_owner_login(client, other):
    _, _, account = other
    response = client.post(API + "/auth/login", json={
        "email": account["email"], "password": account["password"], "role": "SUPER_ADMIN",
    })
    assert response.status_code == 403
    assert "token" not in response.json()


def test_owner_boundary(client, owner, headers, tokens, other):
    path, admin, data = other
    for h in headers.values():
        for url in (SCHOOLS, path + "/directory", PLATFORM + "/events"):
            assert client.get(url, headers=h).status_code == 403
        assert client.post(SCHOOLS, headers=h, json={"name": "Another"}).status_code == 403
    assert client.get(API + "/auth/users", headers=owner).status_code == 403
    for role in ("SUPER_ADMIN", "ADMIN"):
        assert client.post(API + "/auth/user/create", headers=headers["admin"],
                           json={**data, "email": "outside@example.org", "role": role}).status_code in (403, 422)
        assert client.patch(API + "/auth/user/" + tokens["student"]["id"] + "/role", headers=headers["admin"],
                            json={"role": role}).status_code in (403, 422)
    second = auth(login(client, data["email"], data["password"])["token"])
    people = client.get(API + "/auth/users", headers=second).json()
    assert [a["id"] for a in people] == [admin["id"]]
    sid = tokens["student"]["id"]
    assert client.get(API + "/student/dashboard/" + sid, headers=second).status_code == 404
    assert client.get(API + "/auth/me/" + sid, headers=second).status_code == 404
    assert client.get(API + "/student/dashboard/" + sid, headers=owner).status_code == 200
    assert client.get(API + "/teacher/roster", headers=second).json()["students"] == []
    assert client.get(API + "/moderator/queue", headers=second).json() == []
    assert client.get(API + "/analytics/overview", headers=second).json()["reports_total"] == 0
    assert client.get(path + "/directory", headers=owner).json()[0]["id"] == admin["id"]
    assert client.patch(path + "/admins/" + tokens["admin"]["id"], headers=owner, json={"active": False}).status_code == 404
    assert client.post(API + "/auth/user/" + admin["id"] + "/reset-password",
                       headers=headers["admin"], json={"new_password": data["password"]}).status_code == 404
    assert client.get(PLATFORM + "/events", headers=owner).json()
    assert data["password"] not in client.get(PLATFORM + "/events", headers=owner).text


def test_suspend_and_restore_revokes_sessions(client, owner, other):
    path, admin, data = other
    for url in (path, path + "/admins/" + admin["id"]):
        old = auth(login(client, data["email"], data["password"])["token"])
        assert client.patch(url, headers=owner, json={"active": False}).status_code == 200
        assert client.get(API + "/auth/me", headers=old).status_code in (401, 403)
        assert client.post(API + "/auth/login", json=data).status_code == 403
        assert client.patch(url, headers=owner, json={"active": True}).status_code == 200
        assert client.get(API + "/auth/me", headers=old).status_code == 401
        assert login(client, data["email"], data["password"])["role"] == "ADMIN"


def test_multi_school_registration_needs_active_code(client, owner, other):
    path = other[0]
    code = next(s["code"] for s in client.get(SCHOOLS, headers=owner).json()["schools"] if path.endswith(s["id"]))
    assert client.get(API + "/auth/config").json()["school_code_required"]
    data = {"email": uuid.uuid4().hex + "@example.org", "full_name": "Student", "password": secrets.token_urlsafe(20)}
    assert client.post(API + "/auth/register", json=data).status_code == 400
    assert client.patch(path, headers=owner, json={"active": False}).status_code == 200
    try:
        assert client.post(API + "/auth/register", json={**data, "school_code": code}).status_code == 400
    finally:
        assert client.patch(path, headers=owner, json={"active": True}).status_code == 200


def test_unassigned_admin_is_not_owner(client, other, owner):
    from app.core.security import hash_password
    password = secrets.token_urlsafe(20)
    with SessionLocal() as db:
        row = UserDB(role="ADMIN", email=uuid.uuid4().hex + "@example.org", full_name="Unassigned",
                     password_hash=hash_password(password))
        db.add(row)
        db.commit()
    assert client.post(API + "/auth/login", json={"email": row.email, "password": password}).status_code == 403
    assert client.post(other[0] + "/assign/" + row.id, headers=owner).status_code == 200
    assert login(client, row.email, password)["school_id"] == other[1]["school_id"]


def test_shared_review_does_not_change_another_school(client, headers, owner, other):
    admin = other[2]
    second = auth(login(client, admin["email"], admin["password"])["token"])
    url = BANK + "s?concept_id=PAT-01"
    shared = next(q for q in client.get(url, headers=owner).json() if q["solution_steps"] and not q["validation_issue"])
    decision = {"status": "verified", "bloom_level": "analyse", "learning_objective": "Break patterns into parts"}
    result = client.post(BANK + "/" + shared["id"] + "/status", headers=second, json=decision)
    assert result.status_code == 200, result.text
    local = result.json()["question"]
    assert local["original_id"] == shared["id"] and local["bloom_source"] == "teacher"
    ids = {q["id"] for q in client.get(url, headers=second).json()}
    assert shared["id"] not in ids and local["id"] in ids
    for h in (owner, headers["teacher"]):
        ids = {q["id"] for q in client.get(url, headers=h).json()}
        assert shared["id"] in ids and local["id"] not in ids
        assert client.delete(BANK + "/" + local["id"], headers=h).status_code == 404
    assert client.get(API + "/practice/question/" + local["id"], headers=headers["student"]).status_code == 404
    assert client.delete(BANK + "/" + local["id"], headers=second).status_code == 200


def test_gemini_suggestion_is_not_approval(client, headers, monkeypatch):
    from app.services import ai_content
    url = API + "/knowledge-graph/bloom/suggest"
    body = {"prompt": "What is 2 + 2?", "choices": ["4", "5"]}
    answer = {"bloom_level": "apply", "learning_objective": "Add two numbers"}
    monkeypatch.setattr(ai_content, "_call", lambda *a, **kw: answer)
    assert client.post(url, headers=headers["teacher"], json=body).json() == answer
    assert client.post(url, headers=headers["student"], json=body).status_code == 403
    answer["bloom_level"] = "create"
    assert client.post(url, headers=headers["teacher"], json=body).status_code == 503


def test_written_create_task_is_scoped_and_separate(client, headers, tokens, owner, other):
    with SessionLocal() as db:
        report = _report(db, tokens["student"]["id"], utcnow(), 0.75)
        report.evidence_summary = {"accuracy": 0.75, "correct_answers": 3, "total_questions": 4,
                                   "bloom_confirmed": [{"key": "apply", "right": 1, "total": 2}]}
        db.commit()
    path = API + "/report/" + report.id
    def act(who, action, **values):
        return client.post(path + "/create-task/" + action, headers=headers[who], json=values).status_code
    assert act("teacher", "assign", text="Invent a repeating sequence and explain its rule.") == 200
    assert report.id in {q["id"] for q in client.get(API + "/create-tasks", headers=headers["student"]).json()}
    assert act("student2", "submit", text="ABAB") == 404
    assert act("student", "submit", text="ABABAB. Repeat AB.") == 200
    assert act("student", "submit", text="AAAA") == 409
    assert act("student", "review", text="Good", score=3) == 403
    assert report.id in {q["id"] for q in client.get(API + "/create-tasks", headers=headers["teacher"]).json()}
    assert act("teacher", "review", text="Both pattern and explanation are correct.", score=3) == 200
    admin = other[2]
    second = auth(login(client, admin["email"], admin["password"])["token"])
    assert client.get(path, headers=second).status_code == 404
    assert client.get(path, headers=owner).status_code == 200
    result = client.get(path, headers=headers["student"]).json()
    assert result["creative_task"]["score"] == 3
    assert result["evidence_summary"]["accuracy"] == 0.75
    summary = client.get(SCHOOLS, headers=owner).json()["schools"]
    school = next(s for s in summary if s["id"] == tokens["student"]["school_id"])
    assert school["bloom"]["apply"]["total"] >= 2 and school["bloom"]["create"]["total"] >= 3
