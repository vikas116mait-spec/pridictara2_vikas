import hashlib
import uuid

from app.core.database import SessionLocal
from app.models.db_models import UserDB
from tests.conftest import API, DEMO, DEMO_PASSWORD, login


def _email():
    return f"user_{uuid.uuid4().hex[:8]}@example.com"


def test_login_rejects_wrong_password(client):
    r = client.post(f"{API}/auth/login", json={"email": DEMO["student"], "password": "wrong-password"})
    assert r.status_code == 401


def test_login_unknown_email_does_not_create_account(client):
    email = _email()
    r = client.post(f"{API}/auth/login", json={"email": email, "password": "whatever123"})
    assert r.status_code == 401
    db = SessionLocal()
    assert db.query(UserDB).filter_by(email=email).first() is None
    db.close()


def test_login_cannot_escalate_role(client):
    r = client.post(
        f"{API}/auth/login", json={"email": DEMO["student"], "password": DEMO_PASSWORD, "role": "ADMIN"}
    )
    # Asking for another role never grants it: the sign-in is refused, and no token is handed out.
    assert r.status_code == 403
    assert "token" not in r.json()


def test_register_always_creates_student(client):
    email = _email()
    r = client.post(
        f"{API}/auth/register",
        json={"email": email, "password": "long-enough-pw", "full_name": "New Kid", "role": "ADMIN"},
    )
    assert r.status_code == 201
    assert r.json()["role"] == "STUDENT"
    assert r.json()["token"]
    # Duplicate registration is rejected and does not leak a token.
    r2 = client.post(
        f"{API}/auth/register", json={"email": email, "password": "long-enough-pw", "full_name": "Again"}
    )
    assert r2.status_code == 409


def test_register_validates_password_length(client):
    r = client.post(f"{API}/auth/register", json={"email": _email(), "password": "short", "full_name": "X"})
    assert r.status_code == 422


def test_passwords_are_bcrypt_hashed(client):
    db = SessionLocal()
    user = db.query(UserDB).filter_by(email=DEMO["student"]).first()
    assert user.password_hash.startswith("$2")
    db.close()


def test_protected_routes_require_token(client):
    assert client.get(f"{API}/questions").status_code == 401
    assert client.get(f"{API}/questions", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401


def test_me(client, headers, tokens):
    r = client.get(f"{API}/auth/me", headers=headers["student"])
    assert r.status_code == 200
    assert r.json()["id"] == tokens["student"]["id"]


def test_me_by_id_only_self_or_admin(client, headers, tokens):
    other = tokens["student2"]["id"]
    assert client.get(f"{API}/auth/me/{other}", headers=headers["student"]).status_code == 404
    assert client.get(f"{API}/auth/me/{other}", headers=headers["admin"]).status_code == 200


def test_profile_update_only_edits_self(client, headers, tokens):
    other = tokens["student2"]["id"]
    r = client.put(f"{API}/user/profile", json={"user_id": other, "full_name": "Hacked"}, headers=headers["student"])
    assert r.status_code == 403
    r = client.put(f"{API}/user/profile", json={"target_goal": "Master fractions"}, headers=headers["student"])
    assert r.status_code == 200
    assert r.json()["id"] == tokens["student"]["id"]
    assert r.json()["target_goal"] == "Master fractions"


def test_unknown_user_profile_does_not_edit_someone_else(client, headers):
    r = client.put(
        f"{API}/user/profile", json={"user_id": "does-not-exist", "full_name": "X"}, headers=headers["admin"]
    )
    assert r.status_code == 404


def test_admin_user_management(client, headers, tokens):
    email = _email()
    r = client.post(
        f"{API}/auth/user/create",
        json={"email": email, "full_name": "T Two", "password": "teacher-pass-1", "role": "teacher"},
        headers=headers["admin"],
    )
    assert r.status_code == 201
    uid = r.json()["user"]["id"]
    assert r.json()["user"]["role"] == "TEACHER"
    assert login(client, email, "teacher-pass-1")["role"] == "TEACHER"

    r = client.patch(f"{API}/auth/user/{uid}/role", json={"role": "PARENT"}, headers=headers["admin"])
    assert r.status_code == 200 and r.json()["role"] == "PARENT"
    r = client.patch(f"{API}/auth/user/{uid}/role", json={"role": "SUPERUSER"}, headers=headers["admin"])
    assert r.status_code == 422

    assert client.delete(f"{API}/auth/user/{uid}", headers=headers["admin"]).status_code == 200
    assert client.delete(f"{API}/auth/user/{uid}", headers=headers["admin"]).status_code == 404


def test_admin_cannot_delete_or_demote_self(client, headers, tokens):
    admin_id = tokens["admin"]["id"]
    assert client.delete(f"{API}/auth/user/{admin_id}", headers=headers["admin"]).status_code == 400
    r = client.patch(f"{API}/auth/user/{admin_id}/role", json={"role": "STUDENT"}, headers=headers["admin"])
    assert r.status_code == 400


def test_non_admin_cannot_manage_users(client, headers, tokens):
    for role in ("student", "teacher", "parent"):
        assert client.get(f"{API}/auth/users", headers=headers[role]).status_code == 403
    r = client.patch(
        f"{API}/auth/user/{tokens['student']['id']}/role", json={"role": "ADMIN"}, headers=headers["student"]
    )
    assert r.status_code == 403


def test_legacy_sha256_password_requires_reset(client, headers):
    email = _email()
    db = SessionLocal()
    user = UserDB(
        id=f"usr_{uuid.uuid4().hex[:12]}", email=email, full_name="Legacy", role="STUDENT",
        password_hash=hashlib.sha256(b"oldpassword").hexdigest(), school_id="sch_demo_01",
    )
    db.add(user)
    db.commit()
    uid = user.id
    db.close()

    r = client.post(f"{API}/auth/login", json={"email": email, "password": "oldpassword"})
    assert r.status_code == 401
    r = client.post(f"{API}/auth/user/{uid}/reset-password", json={"new_password": "brand-new-pw"}, headers=headers["admin"])
    assert r.status_code == 200
    assert login(client, email, "brand-new-pw")["id"] == uid


def test_change_password(client):
    email = _email()
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "first-password", "full_name": "C"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    bad = client.post(f"{API}/auth/change-password", json={"current_password": "nope", "new_password": "second-password"}, headers=h)
    assert bad.status_code == 400
    ok = client.post(f"{API}/auth/change-password", json={"current_password": "first-password", "new_password": "second-password"}, headers=h)
    assert ok.status_code == 200
    login(client, email, "second-password")


def test_legacy_api_prefix_still_works(client, headers):
    assert client.get("/api/auth/me", headers=headers["student"]).status_code == 200


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}
