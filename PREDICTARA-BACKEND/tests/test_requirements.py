"""Behaviour required by the product requirements document (docs/Final.docx)."""

import uuid

from app.core.database import SessionLocal
from app.models.db_models import AssessmentSessionDB, CurriculumRecordDB
from app.services.graph import DEPENDENCY_RELATIONS, canonical_id, parse_edge

API = "/api/v1"
CHAPTER = "CH01_PAT"


def _new_student(client):
    email = f"req_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "a-good-passphrase", "full_name": "Req Student",
                                                     "school_code": "DEMO_SCH_01"})
    assert r.status_code == 201, r.text
    from tests.conftest import enrol_in_maths
    enrol_in_maths(r.json()["id"])
    return r.json()["id"], {"Authorization": f"Bearer {r.json()['token']}"}


def _key(session_id):
    db = SessionLocal()
    try:
        return {q["id"]: q for q in db.query(AssessmentSessionDB).filter_by(id=session_id).first().questions}
    finally:
        db.close()


def _take(client, h, right: bool, chapter_id=CHAPTER, reassessment=False, note=None, change_mind=False):
    params = {"chapter_id": chapter_id, "reassessment": reassessment}
    if note:
        params["learning_difficulty_note"] = note
    gen = client.get(f"{API}/diagnostic/generate", params=params, headers=h).json()
    key = _key(gen["session_id"])
    evidence = []
    for q in gen["questions"]:
        options = key[q["id"]]["options"]
        good = next(o["id"] for o in options if o["is_correct"])
        bad = next(o["id"] for o in options if not o["is_correct"])
        # Always model a measured attempt, including shuffled advanced questions (170 s benchmark).
        item = {"question_id": q["id"], "selected_option_id": good if right else bad, "time_spent_seconds": 60}
        if change_mind:
            item.update(answer_changes=1, first_selected_option_id=bad if right else good)
        evidence.append(item)
    r = client.post(f"{API}/pipeline/evaluate", json={"session_id": gen["session_id"], "evidence_list": evidence}, headers=h)
    assert r.status_code == 200, r.text
    return gen, r.json()


def test_chapter_diagnostic_uses_only_real_questions_in_the_blueprint(client):
    _, h = _new_student(client)
    gen = client.get(f"{API}/diagnostic/generate", params={"chapter_id": CHAPTER}, headers=h).json()
    # As many real questions as the chapter has, up to the blueprint's 20; never a filler question.
    assert 8 <= gen["total_questions"] <= 20 and gen["real_questions"] == gen["total_questions"]
    assert not any(q["id"].startswith("diag_gen_") for q in gen["questions"])
    limits = {"basic_understanding": 5, "concept_application": 5, "conceptual_reasoning": 4,
              "prerequisite_understanding": 4, "higher_order_thinking": 2}
    assert sum(gen["blueprint"].values()) == gen["total_questions"]
    assert all(gen["blueprint"][k] <= n for k, n in limits.items())
    # The chapter has 24 concepts; one test covers at most eight, two questions each, from anywhere in the chapter.
    assert gen["chapter_concept_count"] == 24 and 2 <= len(gen["resolved_concepts"]) <= 8
    assert all(q["concept_id"].startswith(("PAT-", "G5-", "G4-")) or "-" in q["concept_id"] for q in gen["questions"])


def test_prerequisites_follow_dependency_links_only(client):
    from app.services.diagnostic_generator import _resolve_chapter_concepts

    db = SessionLocal()
    try:
        resolved = _resolve_chapter_concepts(db, None, "FRC-17", 6, "Mathematics")
        allowed = set()
        for st, rel in db.query(CurriculumRecordDB.source_or_target, CurriculumRecordDB.relation).filter_by(record_type="edge"):
            parsed = parse_edge(st)
            if parsed and parsed[1] == "FRC-17" and rel in DEPENDENCY_RELATIONS:
                allowed.add(parsed[0])
    finally:
        db.close()
    assert allowed and {c["id"] for c in resolved["prerequisite_concepts"]} <= allowed


def test_legacy_fraction_ids_resolve_to_cig_concepts(client):
    from app.services.diagnostic_generator import _resolve_chapter_concepts

    _, h = _new_student(client)
    db = SessionLocal()
    try:
        assert canonical_id("equivalent_fractions") == "FRC-09"
        resolved = _resolve_chapter_concepts(db, None, canonical_id("equivalent_fractions"), 6, "Mathematics")
    finally:
        db.close()
    assert [c["id"] for c in resolved["target_concepts"]] == ["FRC-09"]
    assert all(c["id"].startswith(("FRC-", "PRM-", "G5-")) for c in resolved["prerequisite_concepts"])
    # One topic has too few real questions for a fair check without AI: the student is told, not given fillers.
    r = client.get(f"{API}/diagnostic/generate", params={"mode": "concept", "concept_id": "equivalent_fractions"}, headers=h)
    assert r.status_code == 409 or all(q["concept_id"].startswith(("FRC-", "PRM-", "G5-")) for q in r.json()["questions"])
    seed = client.get(f"{API}/questions", headers=h).json()
    assert {q["concept_id"] for q in seed} <= {"FRC-02", "FRC-09", "FRC-17", "FRC-20"}


def test_note_and_first_attempts_are_recorded(client, headers):
    _, h = _new_student(client)
    gen, out = _take(client, h, right=True, note="  I mix up square and triangular numbers  ", change_mind=True)
    ev = out["evidence_summary"]
    n = gen["total_questions"]
    # Every final answer is right, but none was right at the first attempt.
    assert ev["correct_answers"] == n and ev["first_attempt_correct"] == 0 and ev["changed_to_correct"] == n
    assert all(d["first_attempt_accuracy"] == 0 for d in out["diagnoses"])
    report = client.get(f"{API}/report/{out['report_id']}", headers=h).json()
    assert report["learning_difficulty_note"] == "I mix up square and triangular numbers"
    item = report["graded_items"][0]
    assert item["first_selected_text"] and item["first_attempt_correct"] is False and item["answer_changes"] == 1
    assert client.get(f"{API}/report/{out['report_id']}", headers=headers["teacher"]).json()["learning_difficulty_note"]


def test_adaptive_keeps_the_note_and_the_question_range(client):
    _, h = _new_student(client)
    start = client.post(f"{API}/diagnostic/adaptive/start",
                        json={"chapter_id": CHAPTER, "learning_difficulty_note": "word problems"}, headers=h).json()
    most = start["progress"]["max_questions"]
    # Never promises more questions than the chapter really has.
    assert 8 <= most <= 20 and start["progress"]["min_questions"] == min(15, most)
    key = _key(start["session_id"])
    view = start
    while view["question"]:
        q = key[view["question"]["id"]]
        bad = [o["id"] for o in q["options"] if not o["is_correct"]]
        good = next(o["id"] for o in q["options"] if o["is_correct"])
        view = client.post(f"{API}/diagnostic/adaptive/{start['session_id']}/answer", headers=h, json={
            "question_id": q["id"], "selected_option_id": good, "time_spent_seconds": 15,
            "answer_changes": 1, "first_selected_option_id": bad[0]}).json()
    assert view["progress"]["answered"] >= start["progress"]["min_questions"]
    out = client.post(f"{API}/diagnostic/adaptive/{start['session_id']}/finish", headers=h).json()
    assert out["evidence_summary"]["first_attempt_correct"] == 0
    assert client.get(f"{API}/report/{out['report_id']}", headers=h).json()["learning_difficulty_note"] == "word problems"


def test_gap_that_survives_a_retake_is_escalated(client, headers):
    sid, h = _new_student(client)
    first_gen, first = _take(client, h, right=False)
    weak = first["weak_concepts"]
    assert weak
    wrong_twice = [d for d in first["diagnoses"] if d["status"] == "weak"]
    # The CIG's misconception library is consulted after repeated errors, and never from a single answer.
    assert any(d["candidate_misconceptions"] for d in wrong_twice)
    assert all(not d["candidate_misconceptions"] for d in first["diagnoses"] if d["status"] == "insufficient_evidence")
    assert any(d["linked_prerequisites"] for d in first["diagnoses"]), "weak prerequisites are linked to later concepts"

    retake_gen, retake = _take(client, h, right=False, reassessment=True)
    # A retake tests the same concepts, so the two reports can be compared.
    assert set(retake_gen["resolved_concepts"]) == set(first_gen["resolved_concepts"])
    persistent = [d for d in retake["diagnoses"] if d["persistent_gap"]]
    assert persistent and all("teacher support" in d["reason"] for d in persistent)
    assert any(p["is_additional"] for p in retake["prescription"]) or any(p["reason"] for p in retake["prescription"])
    assert all(not i["is_projected"] for i in retake["learning_impact"] if i["concept_id"] in weak)

    dash = client.get(f"{API}/student/dashboard/{sid}", headers=h).json()
    assert dash["persistent_gaps"] and dash["recommended_modules"]
    assert {"module_id", "status", "progress_percent", "is_additional"} <= set(dash["recommended_modules"][0])

    analytics = client.get(f"{API}/teacher/analytics", params={"chapter_id": CHAPTER}, headers=headers["teacher"]).json()
    me = next(s for s in analytics["students_requiring_intervention"] if s["student_id"] == sid)
    assert me["needs_further_intervention"] and me["recommended_modules"]
    assert analytics["improvement"]["retakes"] >= 1 and analytics["improvement"]["gaps_persisting_on_retake"] >= 1
    assert all(g["concept"].startswith("PAT-") for g in analytics["class_concept_gaps"])
    heat = client.get(f"{API}/analytics/class/heatmap", params={"chapter_id": CHAPTER}, headers=headers["teacher"]).json()
    assert heat["concepts"] and all(c["id"].startswith("PAT-") for c in heat["concepts"])

    weekly = client.get(f"{API}/teacher/weekly-report", headers=headers["teacher"]).json()
    row = next(s for s in weekly["students"] if s["student_id"] == sid)
    assert row["diagnostics"] == 2 and row["persistent_gaps"]
    assert any(s["student_id"] == sid for s in weekly["needs_attention"])
    assert weekly["summary"]["diagnostics"] >= 2 and weekly["new_gaps"]
    assert client.get(f"{API}/teacher/weekly-report", headers=h).status_code == 403

    # The catalog adds the prerequisite modules of a concept the student keeps struggling with.
    cid = persistent[0]["concept_id"]
    catalog = client.get(f"{API}/modules/catalog", params={"concept_ids": cid}, headers=h).json()["modules"]
    target = next(m for m in catalog if m["concept_id"] == cid)
    assert target["needs_teacher_support"]
    assert any(e.get("from_your_test") for e in target["worked_examples"]) or target["worked_examples"] == []


def test_modules_are_written_from_the_cig(client, headers):
    _, h = _new_student(client)
    module = client.get(f"{API}/modules/catalog", params={"concept_ids": "PAT-02"}, headers=h).json()["modules"][0]
    assert module["module_id"] == "mod_PAT-02" and module["chapter_id"] == CHAPTER
    assert "ordered sequence of numbers" in module["micro_explanation"]
    assert module["guided_activities"] and module["watch_out_for"]
    assert module["resources"] == [] and module["video_activity"] is None
    # Practice is one real bank question per difficulty, never made-up filler.
    pat1 = client.get(f"{API}/modules/catalog", params={"concept_ids": "PAT-01"}, headers=h).json()["modules"][0]
    for m in (module, pat1):
        assert len(m["practice_questions"]) == 4 and all(q["id"].startswith("q_smp_") for q in m["practice_questions"])

    link = {"title": "Number sequences explained", "url": "https://example.org/sequences", "kind": "video"}
    assert client.post(f"{API}/knowledge-graph/concept/PAT-02/resource", json=link, headers=h).status_code == 403
    assert client.post(f"{API}/knowledge-graph/concept/PAT-02/resource", json={**link, "url": "javascript:alert(1)"},
                       headers=headers["teacher"]).status_code == 422
    r = client.post(f"{API}/knowledge-graph/concept/PAT-02/resource", json=link, headers=headers["teacher"])
    assert r.status_code == 201, r.text
    module = client.get(f"{API}/modules/catalog", params={"concept_ids": "PAT-02"}, headers=h).json()["modules"][0]
    assert module["video_activity"]["url"] == link["url"]
    graph = client.get(f"{API}/knowledge-graph/chapter/{CHAPTER}", headers=headers["teacher"]).json()
    assert any(x["id"] == r.json()["resource"]["id"] for x in graph["resources"])
    assert client.delete(f"{API}/knowledge-graph/record/{r.json()['resource']['id']}", headers=headers["teacher"]).status_code == 200

    # A worksheet lists only real practice questions, one per difficulty.
    pat2 = client.get(f"{API}/modules/worksheet/PAT-02", headers=h).json()["questions"]
    assert [q["difficulty"] for q in pat2] == ["easy", "medium", "hard", "advanced"]
    assert all(q["id"].startswith("q_smp_") for q in pat2)
    sheet = client.get(f"{API}/modules/worksheet/PAT-01", params={"include_answers": True}, headers=h).json()
    assert len(sheet["questions"]) == 4 and not sheet["has_answer_key"] and "answer" not in sheet["questions"][0]
    keyed = client.get(f"{API}/modules/worksheet/PAT-01", params={"include_answers": True}, headers=headers["teacher"]).json()
    assert keyed["has_answer_key"] and keyed["questions"][0]["answer"]
    assert client.get(f"{API}/modules/worksheet/NOPE-1", headers=h).status_code == 404


def test_module_effectiveness_and_intervention_outcome(client, headers):
    sid, h = _new_student(client)
    _, first = _take(client, h, right=False)
    cid = first["weak_concepts"][0]
    iv = client.post(f"{API}/teacher/interventions", headers=headers["teacher"], json={
        "student_id": sid, "concept_id": cid, "observation": "Guessing the rule", "recommended_module_id": f"mod_{cid}"})
    assert iv.status_code == 201
    assert client.post(f"{API}/modules/complete", headers=h,
                       json={"module_id": f"mod_{cid}", "concept_id": cid, "status": "completed"}).status_code == 200
    _take(client, h, right=True, reassessment=True)

    analytics = client.get(f"{API}/teacher/analytics", headers=headers["teacher"]).json()
    row = next(m for m in analytics["module_effectiveness"] if m["concept_id"] == cid)
    assert row["students_completed"] >= 1 and row["students_measured"] >= 1 and row["avg_change"] > 0
    assert analytics["improvement"]["gaps_closed_on_retake"] >= 1
    mine = next(i for i in client.get(f"{API}/teacher/interventions", params={"student_id": sid},
                                      headers=headers["teacher"]).json() if i["concept_id"] == cid)
    # The outcome is measured from the next diagnostic without the teacher typing anything.
    assert mine["mastery_after_source"] == "measured" and mine["improvement"] > 0


def test_a_topic_is_never_listed_as_its_own_prerequisite(client, monkeypatch):
    """PAT-01 has no prerequisite in the graph: its basics are checked instead, but it is not its own prerequisite."""
    from app.core.config import settings
    from app.core.database import SessionLocal
    from app.services.diagnostic_generator import generate_diagnostic_questions

    monkeypatch.setattr(settings, "MIN_TOPIC_TEST_QUESTIONS", 1)  # the sample bank has only a few PAT-01 questions
    db = SessionLocal()
    try:
        result = generate_diagnostic_questions(db, concept_id="PAT-01", grade=6, subject="Mathematics", mode="concept")
    finally:
        db.close()
    assert result["resolved_concepts"] == ["PAT-01"]
    assert "PAT-01" not in result["resolved_prerequisites"]
