import hashlib
import uuid

from app.core.init_db import KG_PATH
from tests.conftest import API


def _kg_hash():
    return hashlib.sha256(KG_PATH.read_bytes()).hexdigest()


def test_full_graph_is_seeded(client, headers):
    full = client.get(f"{API}/knowledge-graph/full", headers=headers["teacher"]).json()
    counts = {k: len(v) for k, v in full["records_by_type"].items()}
    # 189 concepts from the JSON graph plus one starter concept per additional chapter.
    assert counts["concept"] >= 189 + 66
    assert counts["edge"] >= 216
    # 40 from the Class 6 Mathematics graph plus the ones in app/data/curriculum/.
    from app.core.init_db import load_curriculum_files
    extra = sum(1 for b in load_curriculum_files() for r in b["records"] if r["record_type"] == "misconception")
    assert counts["misconception"] == 40 + extra


def test_chapter_graph_uses_exact_ids(client, headers):
    r = client.get(f"{API}/knowledge-graph/chapter/CH01_PAT", headers=headers["teacher"])
    assert r.status_code == 200
    body = r.json()
    ids = {c["id"] for c in body["concepts"]}
    assert ids and all(i.startswith("PAT-") for i in ids)
    for e in body["edges"]:
        src, tgt = [p.strip() for p in e["source_or_target"].split("->")]
        assert src in ids or tgt in ids
    for m in body["misconceptions"]:
        assert set(m["source_or_target"].split("/")) & ids


def test_students_cannot_read_the_concept_graph(client, headers):
    """The CIG stays behind the student interface: students get chapter and topic names, never the graph."""
    for path in ("/knowledge-graph/full", "/knowledge-graph/chapter/CH01_PAT", "/knowledge-graph/chapters",
                 "/knowledge-graph/cross-network", "/knowledge-graph/verification-stats"):
        assert client.get(f"{API}{path}", headers=headers["student"]).status_code == 403, path
        assert client.get(f"{API}{path}", headers=headers["parent"]).status_code == 403, path
    options = client.get(f"{API}/onboarding/options", params={"grade": 6, "subject": "Mathematics"},
                         headers=headers["student"]).json()
    assert len(options["chapters"]) == 10 and options["curriculum"]["board"] == "NCERT"
    # Every topic of every chapter can be picked (no cap), and only its name travels to the student.
    assert len(options["topics"]) >= 172
    assert set(options["topics"][0]) == {"id", "name", "chapter_id"}
    assert all(t["chapter_id"] for t in options["topics"])


def test_unknown_chapter_404(client, headers):
    assert client.get(f"{API}/knowledge-graph/chapter/NOPE", headers=headers["teacher"]).status_code == 404


def test_chapters_have_concept_counts_and_levels(client, headers):
    body = client.get(f"{API}/knowledge-graph/chapters", params={"class_level": 6, "subject": "Mathematics"},
                      headers=headers["teacher"]).json()
    assert body["total_chapters"] == 10
    assert all(ch["concept_count"] > 0 for ch in body["chapters"])
    assert all(ch["class_level"] == 6 for ch in body["chapters"])


def test_export_is_lossless(client, headers):
    body = client.get(f"{API}/knowledge-graph/export", headers=headers["teacher"]).json()
    grades = {ch["class_level"] for ch in body["chapters"]}
    assert {5, 6, 7, 8, 9, 10} <= grades
    concept = body["records_by_type"]["concept"][0]
    assert {"chapter_id", "prefix", "class_level", "subject"} <= set(concept)


def test_edits_do_not_rewrite_seed_file(client, headers):
    before = _kg_hash()
    r = client.post(f"{API}/knowledge-graph/verify/PAT-02",
                    json={"status": "needs_revision", "verification_notes": "check wording"}, headers=headers["teacher"])
    assert r.status_code == 403  # teachers cannot rewrite the shared catalogue
    assert _kg_hash() == before


def test_create_concept_and_edges(client, headers):
    r = client.post(f"{API}/knowledge-graph/concept/create",
                    json={"chapter_id": "CH01_PAT", "name": "Test concept", "description": "d", "prerequisites": ["PAT-01"]},
                    headers=headers["teacher"])
    assert r.status_code == 201, r.text
    cid = r.json()["concept"]["id"]
    assert cid.startswith("PAT-") and r.json()["concept"]["chapter_id"] == "CH01_PAT"
    assert r.json()["created_edges"][0]["source_or_target"] == f"PAT-01 -> {cid}"

    bad = client.post(f"{API}/knowledge-graph/concept/create",
                      json={"chapter_id": "CH01_PAT", "name": "x", "prerequisites": ["NOT-REAL"]}, headers=headers["teacher"])
    assert bad.status_code == 422
    assert client.post(f"{API}/knowledge-graph/concept/create", json={"chapter_id": "NOPE", "name": "x"},
                       headers=headers["teacher"]).status_code == 404

    # Deleting the concept removes its edges.
    d = client.delete(f"{API}/knowledge-graph/record/{cid}", headers=headers["teacher"]).json()
    assert d["removed_edges_count"] == 1


def test_edge_validation(client, headers):
    h = headers["teacher"]
    assert client.post(f"{API}/knowledge-graph/edge/create", json={"source_id": "PAT-01", "target_id": "PAT-01"}, headers=h).status_code == 422
    assert client.post(f"{API}/knowledge-graph/edge/create", json={"source_id": "PAT-01", "target_id": "NOPE-1"}, headers=h).status_code == 422
    # PAT-01 -> PAT-02 exists, so PAT-02 -> PAT-01 would create a cycle.
    assert client.post(f"{API}/knowledge-graph/edge/create", json={"source_id": "PAT-02", "target_id": "PAT-01"}, headers=h).status_code == 422
    # Duplicate of an existing edge.
    assert client.post(f"{API}/knowledge-graph/edge/create", json={"source_id": "PAT-01", "target_id": "PAT-02"}, headers=h).status_code == 409
    ok = client.post(f"{API}/knowledge-graph/edge/create", json={"source_id": "PAT-01", "target_id": "LIN-01"}, headers=h)
    assert ok.status_code == 201, ok.text


def test_custom_question_persists_and_is_gradable(client, headers):
    payload = {
        "concept_id": "PAT-03",
        "bloom_level": "apply", "learning_objective": "Extend a pattern", "solution_steps": ["6 + 2 = 8"],
        "title": f"Custom {uuid.uuid4().hex[:4]}",
        "prompt": "What comes next: 2, 4, 6, ?",
        "options": [
            {"id": "a", "key": "A", "text": "7"},
            {"id": "b", "key": "B", "text": "8", "is_correct": True},
            {"id": "c", "key": "C", "text": "10", "error_category": "IMPULSIVE_GUESS"},
        ],
    }
    r = client.post(f"{API}/knowledge-graph/question/create", json=payload, headers=headers["teacher"])
    assert r.status_code == 201, r.text
    qid = r.json()["question_id"]

    # Saved in the database, not just in memory.
    from app.core.database import SessionLocal
    from app.models.db_models import QuestionDB
    db = SessionLocal()
    assert db.query(QuestionDB).filter_by(id=qid).first() is not None
    db.close()

    # Students get it without the answer, and the practice endpoint (which reveals answers) refuses test questions.
    pub = client.get(f"{API}/practice/question/{qid}", headers=headers["student"]).json()
    assert "correct_option_id" not in pub
    right = f"{qid}_b"
    res = client.post(f"{API}/practice/attempt",
                      json={"module_id": "mod_x", "concept_id": "PAT-03", "question_id": qid, "selected_option_id": right},
                      headers=headers["student"])
    assert res.status_code == 404


def test_custom_question_needs_exactly_one_correct_option(client, headers):
    payload = {"concept_id": "PAT-03", "title": "t", "prompt": "p",
               "options": [{"id": "a", "key": "A", "text": "1"}, {"id": "b", "key": "B", "text": "2"}]}
    assert client.post(f"{API}/knowledge-graph/question/create", json=payload, headers=headers["teacher"]).status_code == 422


def test_verification_stats(client, headers):
    body = client.get(f"{API}/knowledge-graph/verification-stats", params={"class_level": 6, "subject": "Mathematics"},
                      headers=headers["teacher"]).json()
    assert body["total_records"] > 0
    pat = next(c for c in body["chapters"] if c["prefix"] == "PAT")
    assert pat["total"] > 0


def test_classes_and_subjects(client, headers):
    body = client.get(f"{API}/curriculum/classes-and-subjects", headers=headers["student"]).json()
    assert [(c["class_level"], c["subjects"]) for c in body["classes"]] == [
        (6, ["Mathematics", "Science"]), (7, ["Mathematics", "Science"])]
    assert {c["class_level"] for c in body["curricula"]} == {6, 7}
    six_math = next(c for c in body["curricula"] if c["class_level"] == 6 and c["subject"] == "Mathematics")
    assert six_math["chapters_count"] == 10
    assert body["default"] == {"class_level": 6, "subject": "Mathematics"}
