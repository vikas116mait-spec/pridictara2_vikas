"""Authority comes from a current subject class, even on endpoints without a class selector."""
from datetime import timedelta

import pytest

from app.core.database import SessionLocal, utcnow
from app.models.db_models import CurriculumRecordDB, ModuleCompletionDB
from tests.conftest import API
from tests.test_classes_messages import _account, _student
from tests.test_teacher_workspace import _report


def _create(client, admin, teacher_id, subject, name="6A"):
    return client.post(API + "/classes", headers=admin, json={
        "name": name, "teacher_id": teacher_id, "subject": subject, "grade_level": 6,
    })


def _roster(client, actor):
    response = client.get(API + "/teacher/roster", headers=actor)
    assert response.status_code == 200
    return {row["id"]: row["classes"] for row in response.json()["students"]}


@pytest.fixture(scope="module")
def school(client, headers):
    admin = headers["admin"]
    maths_id, maths = _account(client, headers, "TEACHER", "Maths teacher")
    science_id, science = _account(client, headers, "TEACHER", "Science teacher")
    spare_id, spare = _account(client, headers, "TEACHER", "New teacher")
    shared, student = _student(client)
    other, _ = _student(client)
    m = _create(client, admin, maths_id, "Maths").json()["class"]
    s = _create(client, admin, science_id, "Science").json()["class"]
    assert client.post(API + "/classes/join", headers=student, json={"code": m["join_code"]}).status_code == 200
    assert client.post(API + "/classes/" + s["id"] + "/students", headers=admin,
                       json={"student_ids": [shared, other]}).json()["added"] == 2
    with SessionLocal() as db:
        when = utcnow() - timedelta(hours=1)
        mr = _report(db, shared, when, 0.5).id
        sr = _report(db, shared, when + timedelta(minutes=1), 0.95, chapter="CH01_SCI6", subject="Science").id
        wrong_grade = _report(db, shared, when + timedelta(minutes=2), 0.75)
        wrong_grade.grade_level = 7
        _report(db, other, when, 0.25, chapter="CH01_SCI6", subject="Science")
        topic = db.query(CurriculumRecordDB).filter_by(subject="Science", class_level=6, record_type="concept").first().id
        for cid in ("PAT-01", topic):
            db.add(ModuleCompletionDB(user_id=shared, module_id="mod_" + cid, concept_id=cid, status="completed"))
        db.commit()
    return dict(maths=maths, science=science, spare=spare, student=student, shared=shared, other=other,
                maths_id=maths_id, spare_id=spare_id, m=m, s=s, mr=mr, sr=sr, science_topic=topic)


def test_rosters_and_school_directory(client, headers, school):
    d = school
    shared = d["shared"]
    assert not _roster(client, d["spare"])
    assert client.get(API + "/classes", headers=d["spare"]).json()["classes"] == []
    assert client.get(API + "/moderator/queue", headers=d["spare"]).json() == []
    assert set(_roster(client, d["maths"])) == {shared}
    assert set(_roster(client, d["science"])) == {shared, d["other"]}
    assert [c["subject"] for c in _roster(client, d["maths"])[shared]] == ["Mathematics"]
    assert {c["subject"] for c in _roster(client, headers["admin"])[shared]} == {"Mathematics", "Science"}
    assert {c["id"] for c in client.get(API + "/classes", headers=d["student"]).json()["classes"]} == {
        d["s"]["id"], d["m"]["id"]}
    for suffix in ("/teacher/analytics", "/teacher/weekly-report", "/moderator/queue", "/analytics/class/trends",
                   "/analytics/class/heatmap", "/followups/queue"):
        assert client.get(API + suffix, headers=d["maths"], params={"class_id": d["s"]["id"]}).status_code == 404
    for prefix in ("/report/latest/", "/student/dashboard/", "/family/code/", "/messages/thread/", "/followups/student/"):
        assert client.get(API + prefix + d["other"], headers=d["maths"]).status_code == 404


def test_shared_student_keeps_subject_reports_separate(client, school):
    d = school
    sid = d["shared"]
    for role, good, bad, concept in (("maths", "mr", "sr", "PAT-01"), ("science", "sr", "mr", d["science_topic"])):
        h = d[role]
        queue = client.get(API + "/moderator/queue", headers=h).json()
        assert [r["id"] for r in queue if r["student_id"] == sid] == [d[good]]
        assert client.get(API + "/report/" + d[good], headers=h).status_code == 200
        assert client.get(API + "/report/" + d[bad], headers=h).status_code == 404
        assert client.post(API + "/report/" + d[bad] + "/focus-plan", headers=h).status_code == 404
        assert client.post(API + "/moderator/approve/" + d[bad], json={}, headers=h).status_code == 404
        latest = client.get(API + "/report/latest/" + sid, headers=h).json()
        assert latest["subject"] == ("Science" if role == "science" else "Mathematics")
        history = client.get(API + "/user/" + sid + "/history", headers=h).json()["attempts"]
        assert [r["report_id"] for r in history] == [d[good]]
        dashboard = client.get(API + "/student/dashboard/" + sid, headers=h).json()
        assert dashboard["completed_modules"] == ["mod_" + concept]
        assert d[bad] not in str(dashboard)
        assert d[bad] not in client.get(API + "/analytics/student/" + sid + "/progress", headers=h).text
        assert client.get(API + "/modules/catalog", params={"user_id": sid, "concept_ids": concept}, headers=h).status_code == 200
    assert len(client.get(API + "/user/" + sid + "/history", headers=d["student"]).json()["attempts"]) == 3


def test_only_admin_controls_teaching_and_enrolment(client, headers, school):
    d = school
    admin, h = headers["admin"], d["maths"]
    url = API + "/classes/" + d["m"]["id"]
    assert _create(client, h, d["maths_id"], "Maths").status_code == 403
    for teacher, subject in [(d["shared"], "Maths"), (d["spare_id"], "Other")]:
        assert _create(client, admin, teacher, subject).status_code == 422
    assert client.get(url + "/candidates", headers=h).status_code == 403
    assert client.post(url + "/students", headers=h, json={"student_ids": [d["other"]]}).status_code == 403
    assert client.delete(url + "/students/" + d["shared"], headers=h).status_code == 403
    assert client.put(url, headers=h, json={"subject": "Science"}).status_code == 422
    assert client.post(url + "/assignments", headers=h, json={"kind": "skill_check", "chapter_id": "CH01_SCI6"}).status_code == 422
    for topic, report in [(d["science_topic"], d["mr"]), ("PAT-01", d["sr"])]:
        res = client.post(API + "/teacher/interventions", headers=h, json={
            "student_id": d["shared"], "concept_id": topic, "observation": "Review", "report_id": report})
        assert res.status_code == 404


def test_removal_and_transfer_revoke_previous_access(client, headers):
    admin = headers["admin"]
    one, first = _account(client, headers, "TEACHER", "First")
    two, second = _account(client, headers, "TEACHER", "Second")
    sid, student = _student(client)
    k = _create(client, admin, one, "Mathematics", "6B").json()["class"]
    url = API + "/classes/" + k["id"]
    assert client.post(url + "/students", headers=admin, json={"student_ids": [sid]}).status_code == 200
    assert sid in _roster(client, first) and sid not in _roster(client, second)
    changed = client.put(url, headers=admin, json={"teacher_id": two}).json()["class"]
    assert k["join_code"] != changed["join_code"]
    assert client.get(url, headers=first).status_code == 404
    assert sid not in _roster(client, first) and sid in _roster(client, second)
    assert client.delete(url + "/students/" + sid, headers=admin).status_code == 200
    assert client.get(API + "/student/dashboard/" + sid, headers=second).status_code == 404
    assert client.post(API + "/classes/join", headers=student, json={"code": k["join_code"]}).status_code == 404
    assert client.post(API + "/classes/join", headers=student, json={"code": changed["join_code"]}).status_code == 404
    fresh = client.get(url, headers=second).json()["class"]["join_code"]
    assert client.post(API + "/classes/join", headers=student, json={"code": fresh}).status_code == 200
    for role in ("PARENT", "TEACHER"):
        assert client.patch(API + "/auth/user/" + two + "/role", headers=admin, json={"role": role}).status_code == 200
    assert client.get(API + "/teacher/roster", headers=second).status_code == 401
    from app.models.db_models import UserDB
    from tests.conftest import login
    with SessionLocal() as db:
        email = db.get(UserDB, two).email
    fresh_token = login(client, email, "a-good-passphrase")["token"]
    assert not _roster(client, {"Authorization": f"Bearer {fresh_token}"})


def test_import_never_guesses_between_same_named_subject_classes(client, headers, school):
    from tests.test_family_import import _csv, _upload

    content = _csv("Student Name,Grade,Class name", "New student,6,6A")
    for preview in (True, False):
        response = _upload(client, headers, content, dry_run=preview).json()
        assert response["summary"]["ready"] == 0
        assert "Several classes" in response["rows"][0]["errors"][0]


def test_multiple_subjects_stay_paired_with_each_student(client, headers):
    from app.models.db_models import FollowupDB

    admin = headers["admin"]
    tid, teacher = _account(client, headers, "TEACHER", "Two subject teacher")
    first, _ = _student(client)
    second, _ = _student(client)
    maths = _create(client, admin, tid, "Maths", "Multi maths").json()["class"]
    science = _create(client, admin, tid, "Science", "Multi science").json()["class"]
    maths_url, science_url = [API + "/classes/" + k["id"] + "/students" for k in (maths, science)]
    for url, sid in ((maths_url, first), (science_url, second)):
        assert client.post(url, headers=admin, json={"student_ids": [sid]}).json()["added"] == 1
    accounts = client.get(API + "/auth/users", headers=admin).json()
    assert next(u for u in accounts if u["id"] == tid)["teaching_subjects"] == ["Mathematics", "Science"]
    with SessionLocal() as db:
        now = utcnow() - timedelta(days=1)
        a = _report(db, first, now, 0.5).id
        b = _report(db, first, now + timedelta(hours=1), 0.9, chapter="CH01_SCI6", subject="Science").id
        c = _report(db, second, now, 0.7).id
        d = _report(db, second, now, 0.8, chapter="CH01_SCI6", subject="Science").id
        db.commit()

    def reports(**params):
        return {r["id"] for r in client.get(API + "/moderator/queue", headers=teacher, params=params).json()}

    assert reports() == {a, d}
    assert client.get(API + "/report/" + b, headers=teacher).status_code == 404
    assert client.get(API + "/report/" + c, headers=teacher).status_code == 404
    assert client.post(science_url, headers=admin, json={"student_ids": [first]}).json()["added"] == 1
    assert reports() == {a, b, d}
    assert reports(class_id=maths["id"]) == {a}
    assert reports(class_id=science["id"]) == {b, d}
    assert len(_roster(client, teacher)[first]) == 2
    preview = client.post(API + "/messages/progress", headers=teacher, json={"class_id": maths["id"]}).json()["preview"]
    assert "50% correct" in preview and "90% correct" not in preview
    body = {"student_ids": [first], "activity_id": "perimeter_vs_area", "concept_id": "PER-15"}
    assert client.post(API + "/followups", headers=teacher, json={**body, "report_id": b}).status_code == 422
    fid = client.post(API + "/followups", headers=teacher, json=body).json()["created"][0]
    with SessionLocal() as db:
        assert db.get(FollowupDB, fid).report_id == a
    assert client.delete(maths_url + "/" + first, headers=admin).status_code == 200
    assert reports() == {b, d}
    assert client.get(API + "/report/" + a, headers=teacher).status_code == 404
    assert client.get(API + "/followups/" + fid, headers=teacher).status_code == 404
    assert len(_roster(client, teacher)[first]) == 1


def test_subject_choices_follow_curriculum_by_grade(client, headers, tokens):
    from app.models.db_models import ChapterDB

    subject = "History"
    admin, teacher_id = headers["admin"], tokens["teacher"]["id"]
    with SessionLocal() as db:
        db.add(ChapterDB(id="subject-test", number=1, name="New chapter", prefix="HIS",
                         domain="History", subject=subject, class_level=6))
        db.commit()
    try:
        response = _create(client, admin, teacher_id, "history", "Grade 6 History")
        assert response.status_code == 201
        k = response.json()["class"]
        assert k["subject"] == subject
        assert client.post(API + "/classes", headers=admin, json={
            "name": "Grade 7 History", "grade_level": 7, "subject": subject, "teacher_id": teacher_id,
        }).status_code == 422
        assert client.get(API + "/classes/" + k["id"], headers=headers["teacher"]).status_code == 200
        assert client.delete(API + "/classes/" + k["id"], headers=admin).status_code == 200
    finally:
        with SessionLocal() as db:
            db.query(ChapterDB).filter_by(id="subject-test").delete()
            db.commit()
