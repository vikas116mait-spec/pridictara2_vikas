import pytest

from app.core.config import settings

API = "/api/v1"


def demo(client, role):
    return client.post(f"{API}/auth/demo-login", json={"role": role})


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    return monkeypatch


def test_development_offers_every_role(client):
    assert client.get(f"{API}/auth/config").json()["demo_roles"] == ["STUDENT", "TEACHER", "PARENT", "ADMIN"]
    r = demo(client, "teacher")
    assert r.status_code == 200 and r.json()["role"] == "TEACHER"
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.json()["email"] == "sarah.davis@predictara.edu"


def test_production_offers_none_by_default(client, production):
    assert client.get(f"{API}/auth/config").json()["demo_roles"] == []
    for role in ("STUDENT", "TEACHER", "PARENT", "ADMIN"):
        assert demo(client, role).status_code == 403


def test_production_offers_only_the_listed_roles(client, production):
    production.setattr(settings, "DEMO_LOGIN_ROLES", "student, TEACHER,nonsense")
    assert client.get(f"{API}/auth/config").json()["demo_roles"] == ["STUDENT", "TEACHER"]
    assert demo(client, "STUDENT").json()["role"] == "STUDENT"
    assert demo(client, "ADMIN").status_code == 403
    assert demo(client, "NONSENSE").status_code == 403
