from collections import Counter
from datetime import timedelta

import pytest

from app.core.database import SessionLocal, utcnow
from app.models.db_models import (
    AssessmentAttemptDB,
    ClassDB,
    ClassMemberDB,
    CurriculumRecordDB,
    DiagnosticReportDB,
    MessageDB,
    UserDB,
)
from tests.conftest import API


@pytest.fixture
def verified(client):
    with SessionLocal() as db:
        query = db.query(CurriculumRecordDB).filter(CurriculumRecordDB.id.like("AS-SMP-%"))
        old = {r.id: r.status for r in query}
        query.update({"status": "verified"}, synchronize_session=False)
        db.commit()
        try:
            yield
        finally:
            for r in query:
                r.status = old[r.id]
            db.commit()


@pytest.fixture
def classroom(client, headers, tokens):
    h = headers["admin"]
    k = client.post(API + "/classes", headers=h, json={"name": "Workspace test", "teacher_id": tokens["teacher"]["id"]}).json()["class"]
    url = API + "/classes/" + k["id"]
    ids = [tokens[role]["id"] for role in ("student", "student2")]
    assert client.post(url + "/students", headers=h, json={"student_ids": ids}).status_code == 200
    try:
        yield k, url, ids
    finally:
        client.delete(url, headers=h)


def test_all_chapters(client, headers, verified):
    h = headers["student"]
    ids = {c["id"] for c in client.get(API + "/onboarding/options", headers=h).json()["chapters"]}
    r = client.get(API + "/diagnostic/generate", params={"mode": "subject"}, headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert {q["chapter_id"] for q in data["questions"]} == ids
    assert data["difficulty_counts"] == {"easy": 6, "medium": 8, "hard": 4, "advanced": 2}
    assert len({q["prompt"] for q in data["questions"]}) == 20


def test_combined_assignment(client, headers, classroom, verified):
    k, url, (s1, s2) = classroom
    teacher, first, second = (headers[role] for role in ("teacher", "student", "student2"))
    roster = client.get(API + "/teacher/roster", headers=teacher).json()["students"]
    row = next(r for r in roster if r["id"] == s1)
    assert any(c["mine"] and c["id"] == k["id"] for c in row["classes"])
    assert client.get(API + "/teacher/roster", headers=first).status_code == 403
    chapters = ["CH01_PAT", "CH07_FRC"]
    work = {"kind": "skill_check", "chapter_ids": chapters}
    for bad in ([], ["outsider"]):
        assert client.post(url + "/assignments", headers=teacher, json={**work, "student_ids": bad}).status_code == 422
    res = client.post(url + "/assignments/scoped", headers=teacher, json={**work, "student_ids": [s1]})
    assert res.status_code == 201, res.text
    aid = res.json()["assignment"]["id"]
    assert not client.get(url, headers=second).json()["assignments"]
    assert all(a["id"] != aid for a in client.get(API + "/student/assignments", headers=second).json()["assignments"])
    params = {"mode": "chapters", "chapter_ids": ",".join(chapters)}
    for invalid in ("CH01_PAT", "CH01_PAT,CH01_PAT", "CH01_PAT,missing"):
        assert client.get(API + "/diagnostic/generate", headers=first,
                          params={**params, "chapter_ids": invalid}).status_code == 422
    resp = client.get(API + "/diagnostic/generate", headers=first, params=params)
    assert resp.status_code == 200, resp.text
    gen = resp.json()
    assert Counter(q["chapter_id"] for q in gen["questions"]) == {ch: 10 for ch in chapters}
    evidence = [{"question_id": q["id"], "selected_option_id": q["options"][0]["id"],
                 "time_spent_seconds": 50} for q in gen["questions"]]
    result = client.post(API + "/pipeline/evaluate", headers=first,
                         json={"session_id": gen["session_id"], "evidence_list": evidence}).json()
    report = client.get(API + "/report/" + result["report_id"], headers=teacher).json()
    assert sum(r["correct"] for r in report["chapter_results"]) == result["evidence_summary"]["correct_answers"]
    assert [r["total"] for r in report["chapter_results"]] == [10, 10]
    detail = client.get(url, headers=teacher).json()
    assert detail["assignments"][0]["by_student"] == {s1: "done"}
    assert {s["id"]: s["assignments_total"] for s in detail["students"]} == {s1: 1, s2: 0}


def _report(db, sid, when, score, chapter="CH01_PAT", status="APPROVED", subject="Mathematics", evidence="developing"):
    attempt = AssessmentAttemptDB(user_id=sid, selected_chapter_id=chapter, completed_at=when)
    db.add(attempt)
    db.flush()
    report = DiagnosticReportDB(student_id=sid, attempt_id=attempt.id, student_name="Test student",
                                grade_level=6, subject=subject, created_at=when, dispatched_at=when,
                                moderator_status=status, evidence_summary={"accuracy": score},
                                diagnoses_matrix=[{"concept_id": "PAT-01", "concept_name": "Patterns",
                                                   "status": evidence, "score": score,
                                                   "supporting_question_ids": ["one", "two"]}])
    db.add(report)
    db.flush()
    return report


def test_compare_exact_class_and_topic(classroom):
    from app.api.reports import class_comparison

    k, _, (student, _) = classroom
    with SessionLocal() as db:
        now = utcnow()
        school = db.get(UserDB, student).school_id
        db.query(ClassMemberDB).filter_by(class_id="fixture-maths", student_id=student).delete()
        mine = _report(db, student, now, 0.7)
        for i in range(4):
            peer = UserDB(email=f"match{i}@example.com", school_id=school, full_name="Peer", role="STUDENT")
            db.add(peer)
            db.flush()
            _report(db, peer.id, now - timedelta(minutes=2), 0.5 if i else 0.1)
            _report(db, peer.id, now - timedelta(minutes=1), 1, chapter="CH07_FRC")
            if i:
                db.add(ClassMemberDB(student_id=peer.id, class_id=k["id"]))
            db.flush()
            cmp = class_comparison(db, mine)
            assert cmp["scope"] == "class" and cmp["label"] == k["name"]
            assert cmp["enough"] == (i == 3)
        assert cmp["peers"] == 3 and cmp["average"] == 0.5 and cmp["above_share"] == 100
        assert cmp["concepts"]["PAT-01"] == 0.5


def test_summaries_opt_in_release_and_deduplication(client, headers, classroom, tokens):
    from app.models.db_models import ParentStudentLinkDB
    from app.services.weekly_summaries import previous_week, send_week

    k, url, (student, _) = classroom
    assert not k["weekly_summaries"]
    assert client.put(url, headers=headers["student"], json={"weekly_summaries": True}).status_code == 403
    assert client.put(url, headers=headers["teacher"], json={"weekly_summaries": True}).json()["class"]["weekly_summaries"]
    with SessionLocal() as db:
        now = utcnow() + timedelta(days=15)
        start, end = previous_week(now)
        assert (end + timedelta(hours=5, minutes=30)).weekday() == 0 and end - start == timedelta(days=7)
        _report(db, student, start + timedelta(days=1), 0.63)
        _report(db, student, start + timedelta(days=2), 0.93, status="PENDING_REVIEW")
        _report(db, student, start + timedelta(days=3), 0.45, subject="Science")
        _report(db, student, end, 0.18)
        db.query(ParentStudentLinkDB).filter_by(student_id=student).delete()
        assert send_week(db, now) == 0
        db.add(ParentStudentLinkDB(student_id=student, parent_id=tokens["parent"]["id"]))
        cls = db.get(ClassDB, k["id"])
        cls.weekly_since = None
        db.flush()
        assert send_week(db, now) == 0
        cls.weekly_since = start
        db.flush()
        assert send_week(db, now) == 1
        assert send_week(db, now) == 0
        msg = db.query(MessageDB).filter_by(student_id=student, sender_name="Predictara · Weekly summary").one()
        assert "63%" in msg.body and "93%" not in msg.body and "45%" not in msg.body and "18%" not in msg.body
        assert not msg.delivery


def test_recheck_requires_evidence_on_same_topic(classroom):
    from app.api.teacher import _measurement

    _, _, (student, _) = classroom
    with SessionLocal() as db:
        start = utcnow() + timedelta(days=1)
        _report(db, student, start, 0.25)
        _report(db, student, start + timedelta(hours=1), 0.9, evidence="insufficient_evidence")
        assert _measurement(db, db.get(UserDB, "usr_teacher_01"), student, "PAT-01", start) is None
        measured = _report(db, student, start + timedelta(hours=2), 0.65)
        _report(db, student, start + timedelta(hours=3), 0.98)
        result = _measurement(db, db.get(UserDB, "usr_teacher_01"), student, "PAT-01", start)
        assert result["score"] == 0.65 and result["questions"] == 2 and result["report_id"] == measured.id


def test_skipped_chapter_remains_in_report(client, headers, verified):
    from app.services.question_bank import UNSURE

    h = headers["student2"]
    data = client.get(API + "/diagnostic/generate", headers=h,
                      params={"mode": "chapters", "chapter_ids": "CH01_PAT,CH07_FRC"}).json()
    answers = [{"question_id": q["id"], "selected_option_id": UNSURE, "time_spent_seconds": 45}
               for q in data["questions"] if q["chapter_id"] == "CH01_PAT"]
    r = client.post(API + "/pipeline/evaluate", headers=h, json={"session_id": data["session_id"],
                    "chapter_id": "CH01_PAT", "evidence_list": answers})
    assert r.status_code == 200, r.text
    report = client.get(API + "/report/" + r.json()["report_id"], headers=h).json()
    assert not report["chapter_id"]
    assert [row["total"] for row in report["chapter_results"]] == [10, 0]
    assert all(d["status"] == "insufficient_evidence" and not d["candidate_misconceptions"]
               and not d["error_patterns"] for d in report["diagnoses_matrix"])


def test_current_edition_omits_legacy_chapters(client, headers, verified):
    from app.models.db_models import ChapterDB
    from app.services.bank_tests import bank_target

    with SessionLocal() as db:
        target = bank_target(db, "subject", 6, "Mathematics")
        db.add(ChapterDB(id="legacytest", class_level=6, subject="Mathematics", number=2,
                         name="Lines (old book)", domain="Geometry", prefix="LEG"))
        db.flush()
        assert bank_target(db, "subject", 6, "Mathematics") == target
        assert "legacytest" in bank_target(db, "chapters", 6, "Mathematics",
                                           chapter_ids="CH01_PAT,legacytest")["chapter_ids"]
