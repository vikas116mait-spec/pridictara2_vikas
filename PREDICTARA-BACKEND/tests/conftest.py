import os
import tempfile
import warnings

import pytest

# Configure the app for tests before anything imports app.core.config.
_tmpdir = tempfile.mkdtemp(prefix="predictara-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir}/test.db"
os.environ["JWT_SECRET"] = "test-secret-not-for-production-use-0123456789"
os.environ["GEMINI_API_KEY"] = ""
os.environ["MATHPIX_APP_ID"] = ""
os.environ["MATHPIX_APP_KEY"] = ""
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["DEMO_USER_PASSWORD"] = "Demo-Pass-123"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["AI_QUESTIONS_REQUIRE_REVIEW"] = "false"  # individual tests switch review on where they need it

warnings.filterwarnings("ignore", category=DeprecationWarning)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

DEMO_PASSWORD = "Demo-Pass-123"
DEMO = {
    "student": "alex.johnson@predictara.edu",
    "student2": "rohan.sharma@predictara.edu",
    "teacher": "sarah.davis@predictara.edu",
    "admin": "admin@predictara.edu",
    "parent": "parent@predictara.edu",
}
API = "/api/v1"


class LegacyAwareClient(TestClient):
    """
    Answers are only accepted for a question set the server issued. Tests that post seed-bank answers without a
    session_id behave like the legacy client did: it fetched /questions (or /reassessment/questions) first.
    """

    def post(self, url, *args, **kwargs):
        body = kwargs.get("json")
        if str(url).endswith("/pipeline/evaluate") and isinstance(body, dict) and not body.get("session_id"):
            ids = {e.get("question_id", "") for e in body.get("evidence_list") or [] if isinstance(e, dict)}
            source = "/reassessment/questions" if any(i.startswith("reass") for i in ids) else "/questions"
            super().get(f"{API}{source}", headers=kwargs.get("headers"))
        return super().post(url, *args, **kwargs)


def load_sample_bank():
    """
    Loads the real sample question bank. Tests use only real questions (there are no filler questions), so the
    test database needs content just as a real deployment does. Review is off in tests, so drafts are usable.
    """
    import contextlib
    import io
    import sys

    from scripts import load_sample_questions as loader

    argv = sys.argv
    sys.argv = ["load_sample_questions"]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            assert loader.main() == 0, "the sample question bank has problems: run python -m scripts.load_sample_questions"
    finally:
        sys.argv = argv


def enrol_in_maths(*ids):
    """Schoolmates have no implicit access. Give these fixtures an actual teaching relationship."""
    from app.core.database import SessionLocal
    from app.models.db_models import ClassDB, ClassMemberDB

    with SessionLocal() as db:
        if not db.get(ClassDB, "fixture-maths"):
            db.add(ClassDB(id="fixture-maths", teacher_id="usr_teacher_01", school_id="sch_demo_01",
                           grade_level=6, subject="Mathematics", name="Fixture maths", join_code="FXMTH6"))
            db.flush()
        db.add_all(ClassMemberDB(class_id="fixture-maths", student_id=sid) for sid in ids)
        db.commit()


@pytest.fixture(scope="session")
def client():
    with LegacyAwareClient(app) as c:
        load_sample_bank()
        enrol_in_maths("usr_student_01", "usr_student_02")
        yield c


def login(client, email, password=DEMO_PASSWORD):
    r = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="session")
def tokens(client):
    return {role: login(client, email) for role, email in DEMO.items()}


@pytest.fixture(scope="session")
def headers(tokens):
    return {role: {"Authorization": f"Bearer {t['token']}"} for role, t in tokens.items()}


def full_question(client, headers, qid_source="/questions"):
    """Staff view of questions (with answer key), for building test submissions."""
    r = client.get(f"{API}{qid_source}", params={"include_answers": True}, headers=headers["teacher"])
    assert r.status_code == 200
    return r.json()
