"""Only the offered classes (OFFERED_CLASSES, Class 6 and 7 by default) can be picked, tested or set as work."""

import uuid

from app.core.config import settings

API = "/api/v1"


def _email():
    return f"oc_{uuid.uuid4().hex[:10]}@example.com"


def test_other_classes_have_no_chapters_to_pick(client, headers):
    for grade in (5, 8, 9, 10):
        r = client.get(f"{API}/onboarding/options", params={"grade": grade, "subject": "Mathematics"},
                       headers=headers["student"])
        assert r.status_code == 200 and r.json()["chapters"] == [] and r.json()["topics"] == [], grade
    r = client.get(f"{API}/knowledge-graph/chapters", headers=headers["teacher"])
    offered = {c["id"] for c in r.json()["chapters"]}
    assert {c["class_level"] for c in r.json()["chapters"]} == {6, 7}
    r = client.get(f"{API}/knowledge-graph/verification-stats", headers=headers["teacher"])
    stats = {c["chapter_id"] for c in r.json()["chapters"]}
    assert stats and stats <= offered and not stats & {"CH01_NUM5", "CH01_RAT8", "CH06_LIN9", "CH01_REA10"}


def test_a_hidden_chapter_or_topic_cannot_be_tested(client, headers):
    for params in ({"mode": "chapter", "chapter_id": "CH01_RAT8"}, {"mode": "concept", "concept_id": "RAT8-01"},
                   {"mode": "chapter", "chapter_id": "CH01_NUM5"}):
        r = client.get(f"{API}/diagnostic/generate", params=params, headers=headers["student"])
        assert r.status_code == 404 and "not offered" in r.json()["detail"], params


def test_sign_up_and_profile_accept_only_offered_classes(client):
    r = client.post(f"{API}/auth/register", json={"email": _email(), "password": "long-enough-pw",
                                                  "full_name": "Grade Eight", "grade_level": 8})
    assert r.status_code == 422 and "Class 6 or Class 7" in r.text
    r = client.post(f"{API}/auth/register", json={"email": _email(), "password": "long-enough-pw",
                                                  "full_name": "Grade Seven", "school_code": "DEMO_SCH_01", "grade_level": 7})
    assert r.status_code in (200, 201) and r.json()["grade_level"] == 7
    me = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.put(f"{API}/user/profile", headers=me, json={"grade_level": 10}).status_code == 422
    assert client.put(f"{API}/user/profile", headers=me, json={"grade_level": 6}).status_code == 200


def test_classes_and_work_only_for_offered_classes(client, headers, tokens):
    teacher = headers["teacher"]
    assert client.post(f"{API}/classes", headers=headers["admin"], json={"teacher_id": tokens["teacher"]["id"], "name": "9-A", "grade_level": 9}).status_code == 422
    r = client.post(f"{API}/classes", headers=headers["admin"], json={"teacher_id": tokens["teacher"]["id"], "name": "7-B Maths", "grade_level": 7,
                                                              "subject": "Mathematics"})
    assert r.status_code == 201
    class_id = r.json()["class"]["id"]
    assert client.put(f"{API}/classes/{class_id}", headers=teacher, json={"grade_level": 5}).status_code == 422
    for target in ({"chapter_id": "CH01_RAT8"}, {"concept_id": "RAT8-01"}):
        r = client.post(f"{API}/classes/{class_id}/assignments", headers=teacher,
                        json={"kind": "skill_check", **target})
        assert r.status_code == 422 and "Class 6 or Class 7" in r.json()["detail"], target
    r = client.post(f"{API}/classes/{class_id}/assignments", headers=teacher,
                    json={"kind": "skill_check", "chapter_id": "CH13_VSS7"})
    assert r.status_code == 201


def test_import_turns_away_a_class_that_is_not_offered(client, headers):
    content = "Student name,Grade\nOld Grade,8\nRight Grade,Class 7\n".encode("utf-8-sig")
    r = client.post(f"{API}/admin/import/students", headers=headers["admin"],
                    files={"file": ("s.csv", content, "application/octet-stream")}, data={"dry_run": "true"})
    rows = r.json()["rows"]
    assert any("not offered" in e for e in rows[0]["errors"]) and not rows[1]["errors"]


def test_the_setting_brings_other_classes_back(client, headers, monkeypatch):
    monkeypatch.setattr(settings, "OFFERED_CLASSES", "6,7,8")
    body = client.get(f"{API}/curriculum/classes-and-subjects", headers=headers["student"]).json()
    assert [c["class_level"] for c in body["classes"]] == [6, 7, 8]
    r = client.get(f"{API}/onboarding/options", params={"grade": 8, "subject": "Mathematics"},
                   headers=headers["student"])
    assert len(r.json()["chapters"]) == 10



def test_startup_loads_sample_questions_only_for_offered_classes(client, tmp_path):
    import json

    from app.core.database import SessionLocal
    from app.models.db_models import CurriculumRecordDB, QuestionDB
    from app.services import sample_bank

    def line(concept, text):
        return json.dumps({"c": concept, "u": "t", "d": "easy", "k": "basic_understanding", "q": text,
                           "o": ["12", "13", "14", "15"], "m": ["C", "C", "C"], "w": ["one more", "two more", "three"],
                           "s": ["Count them.", "There are 12."]})
    tag = uuid.uuid4().hex[:6]
    (tmp_path / "x.jsonl").write_text("\n".join([line("PAT-01", f"How many in the first box {tag}?"),
                                                  line("RAT8-01", f"How many in the second box {tag}?")]))
    with SessionLocal() as db:
        first = sample_bank.load(db, tmp_path, levels=settings.offered_classes)
        assert (first["added"], first["problems"]) == (1, [])
        db.commit()
        again = sample_bank.load(db, tmp_path, levels=settings.offered_classes)
        assert (again["added"], again["present"]) == (0, 1)
        added = db.query(QuestionDB).filter(QuestionDB.prompt.like(f"%{tag}%")).all()
        assert [q.concept_id for q in added] == ["PAT-01"]
        spec = db.get(CurriculumRecordDB, sample_bank.spec_id(added[0].id))
        assert spec.status == "draft"
        db.delete(spec)
        db.delete(added[0])
        db.commit()


def test_checked_sample_questions_are_approved_but_never_over_a_teacher(client, tmp_path):
    import json

    from app.core.database import SessionLocal
    from app.models.db_models import CurriculumRecordDB, QuestionDB
    from app.services import sample_bank

    def line(text):
        return json.dumps({"c": "PAT-02", "u": "t", "d": "easy", "k": "basic_understanding", "q": text,
                           "o": ["12", "13", "14", "15"], "m": ["C", "C", "C"], "w": ["one more", "two more", "three"],
                           "s": ["Count them.", "There are 12."]})
    tag = uuid.uuid4().hex[:6]
    texts = [f"How many dots in row {n} {tag}?" for n in range(4)]
    (tmp_path / "x.jsonl").write_text("\n".join(line(t) for t in texts[:3]))
    with SessionLocal() as db:
        # Loaded as drafts first (as on a server that ran before automatic approval).
        assert sample_bank.load(db, tmp_path, levels=(6, 7))["added"] == 3
        db.commit()
        rows = {q.prompt: q for q in db.query(QuestionDB).filter(QuestionDB.prompt.like(f"%{tag}%"))}
        specs = {t: db.get(CurriculumRecordDB, sample_bank.spec_id(rows[t].id)) for t in texts[:3]}
        assert {s.status for s in specs.values()} == {"draft"}
        specs[texts[1]].status = "needs_revision"  # a teacher held this one back
        rows[texts[2]].prompt = texts[2] + " (edited)"  # a teacher changed this one's text
        db.commit()

        (tmp_path / "x.jsonl").write_text("\n".join(line(t) for t in texts))
        result = sample_bank.load(db, tmp_path, levels=(6, 7), approve_checked=True)
        assert (result["added"], result["approved"]) == (1, 1)
        db.commit()
        for s in specs.values():
            db.refresh(s)
        assert specs[texts[0]].status == "verified" and specs[texts[0]].verified_by == sample_bank.CHECKED_AUTHOR
        assert specs[texts[1]].status == "needs_revision"
        assert specs[texts[2]].status == "draft"
        new = db.query(QuestionDB).filter(QuestionDB.prompt == texts[3]).one()
        assert db.get(CurriculumRecordDB, sample_bank.spec_id(new.id)).status == "verified"
        assert sample_bank.load(db, tmp_path, levels=(6, 7), approve_checked=True)["approved"] == 0  # safe to repeat

        for q in db.query(QuestionDB).filter(QuestionDB.prompt.like(f"%{tag}%")).all():
            db.delete(db.get(CurriculumRecordDB, sample_bank.spec_id(q.id)))
            db.delete(q)
        db.commit()
