"""The report's class comparison and the AI teaching plan."""
import uuid
from datetime import UTC, datetime, timedelta

from app.core.database import SessionLocal
from app.models.db_models import AssessmentAttemptDB, ClassMemberDB, DiagnosticReportDB, UserDB
from app.services import focus_plan as fp
from app.services.gemini_service import gemini_service
from tests.conftest import full_question

API = "/api/v1"


def _take_test(client, headers):
    qs = full_question(client, headers)
    evidence = [{"question_id": q["id"], "selected_option_id": q["options"][n % 2]["id"],
                 "time_spent_seconds": 30, "answer_changes": 0} for n, q in enumerate(qs)]
    r = client.post(f"{API}/pipeline/evaluate", json={"evidence_list": evidence}, headers=headers["student"])
    assert r.status_code == 200, r.text
    return r.json()["report_id"]


def _add_peers(report_id, n, accuracy):
    db = SessionLocal()
    try:
        mine = db.get(DiagnosticReportDB, report_id)
        me = db.get(UserDB, mine.student_id)
        cid = mine.diagnoses_matrix[0]["concept_id"]
        for _ in range(n):
            uid = f"usr_peer_{uuid.uuid4().hex[:8]}"
            db.add(UserDB(id=uid, email=f"{uid}@example.com", full_name="Peer Student", role="STUDENT",
                          password_hash="x", grade_level=me.grade_level, section="A", school_id=me.school_id))
            attempt_id = str(uuid.uuid4())
            db.flush()
            db.add(ClassMemberDB(class_id="fixture-maths", student_id=uid))
            db.add(AssessmentAttemptDB(id=attempt_id, user_id=uid))
            db.flush()
            db.add(DiagnosticReportDB(
                id=str(uuid.uuid4()), attempt_id=attempt_id, student_id=uid, subject=mine.subject,
                grade_level=mine.grade_level, evidence_summary={"accuracy": accuracy},
                diagnoses_matrix=[{"concept_id": cid, "score": accuracy}],
                created_at=mine.created_at - timedelta(minutes=5) if mine.created_at else datetime.now(UTC),
            ))
        db.commit()
        return cid
    finally:
        db.close()


def test_class_comparison_needs_three_classmates_and_is_hidden_from_the_student(client, headers):
    rid = _take_test(client, headers)
    cid = _add_peers(rid, 2, 0.4)
    teacher_view = client.get(f"{API}/report/{rid}", headers=headers["teacher"]).json()
    before = teacher_view["class_comparison"]
    assert before is None or not before["enough"] or before["peers"] >= 3

    _add_peers(rid, 3, 0.4)
    c = client.get(f"{API}/report/{rid}", headers=headers["teacher"]).json()["class_comparison"]
    assert c["enough"] and c["peers"] >= 3
    assert 0 <= c["average"] <= 1 and 0 <= c["above_share"] <= 100
    assert cid in c["concepts"]
    assert "class_comparison" not in client.get(f"{API}/report/{rid}", headers=headers["student"]).json()


def test_focus_plan_roles_cache_and_cleaning(client, headers, monkeypatch):
    rid = _take_test(client, headers)
    report = client.get(f"{API}/report/{rid}", headers=headers["teacher"]).json()
    real_cid = report["diagnoses_matrix"][0]["concept_id"]
    calls = []

    def fake_generate(purpose, parts, **kw):
        calls.append(purpose)
        assert "EVIDENCE" in parts[0]["text"] and kw.get("schema")
        return ('{"summary": "Knows the basics.", "strength": "Reads carefully.", "watch_for": "",'
                ' "home_tip": "Cook together and halve a recipe.",'
                ' "ask_student": ["How did you choose?"],'
                f' "focus": [{{"concept_id": "{real_cid}", "why": "Chose 2/3.", "teach": "Fraction strips.",'
                '  "check_question": "Which is bigger, 1/2 or 1/3? (1/2)", "minutes": 10},'
                '  {"concept_id": "NOT-REAL", "why": "x", "teach": "x", "check_question": "x"}]}')

    monkeypatch.setattr(gemini_service, "_generate", fake_generate)
    store = {}
    monkeypatch.setattr(gemini_service, "_cache_get", lambda k: store.get(k))
    monkeypatch.setattr(gemini_service, "_cache_put", lambda k, p, v, d: store.__setitem__(k, v))

    assert client.post(f"{API}/report/{rid}/focus-plan", headers=headers["student"]).status_code == 403
    r = client.post(f"{API}/report/{rid}/focus-plan?cached_only=true", headers=headers["teacher"]).json()
    assert r["plan"] is None and calls == []

    plan = client.post(f"{API}/report/{rid}/focus-plan", headers=headers["teacher"]).json()["plan"]
    assert [f["concept_id"] for f in plan["focus"]] == [real_cid]  # the made-up topic is dropped
    assert plan["focus"][0]["teach"] == "Fraction strips." and plan["ask_student"]
    again = client.post(f"{API}/report/{rid}/focus-plan?cached_only=true", headers=headers["teacher"]).json()
    assert again["plan"] == plan and calls == [fp.PURPOSE]

    parent = client.post(f"{API}/report/{rid}/focus-plan", headers=headers["parent"])
    if parent.status_code == 200 and parent.json()["plan"]:
        p = parent.json()["plan"]
        assert "teach" not in p["focus"][0] and "ask_student" not in p and p["home_tip"]


def test_focus_plan_unavailable_without_gemini(client, headers, monkeypatch):
    rid = _take_test(client, headers)
    monkeypatch.setattr(gemini_service, "_generate", lambda *a, **k: None)
    monkeypatch.setattr(gemini_service, "_cache_get", lambda k: None)
    r = client.post(f"{API}/report/{rid}/focus-plan", headers=headers["teacher"]).json()
    assert r == {"plan": None, "available": False, "detail": r["detail"]}
