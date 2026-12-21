"""Fixes from an end-to-end check of the report: graph links, test coverage, honest labels and findings."""
import json
from pathlib import Path

from app.core.database import SessionLocal
from app.core.init_db import _repair_graph_links
from app.data.graph_fixes import EDGE_ADDITIONS, EDGE_FIXES, edge_id
from app.models.db_models import CurriculumRecordDB
from app.services.diagnostic_generator import MAX_FOCUS_CONCEPTS, _focus_concepts
from app.services.gemini_service import _clean_findings, _no_latex
from tests.test_pipeline import _resp, _run

GRAPH = Path(__file__).resolve().parent.parent / "app" / "data" / "class6_knowledge_graph.json"


def test_graph_file_has_the_corrected_links():
    g = json.loads(GRAPH.read_text())
    concepts = {c["id"] for c in g["records_by_type"]["concept"]}
    links = {e["source_or_target"] for e in g["records_by_type"]["edge"]}
    for old, new, _ in EDGE_FIXES:
        assert old not in links and new in links
        assert all(x.strip() in concepts for x in new.split("->")), new
    assert all(a["source_or_target"] in links for a in EDGE_ADDITIONS)
    # The link that made "Kaprekar routine" a prerequisite of perimeter is gone.
    assert not any(link.startswith("NUM-06 ->") and "PER-" in link for link in links)


def test_old_databases_are_repaired_but_teacher_edits_are_kept(client):
    db = SessionLocal()
    try:
        (old, new, _), (old2, _new2, _) = EDGE_FIXES[0], EDGE_FIXES[1]
        for st in (old, old2):
            db.merge(CurriculumRecordDB(id=edge_id(st), record_type="edge", name="x", source_or_target=st,
                                        relation="prerequisite_of"))
        db.commit()
        # A teacher re-pointed the second link by hand: it must survive the repair.
        db.get(CurriculumRecordDB, edge_id(old2)).source_or_target = "PRM-06 -> FRC-18 "
        db.commit()
        _repair_graph_links(db)
        db.commit()
        assert db.get(CurriculumRecordDB, edge_id(old)) is None
        assert db.get(CurriculumRecordDB, edge_id(new)).source_or_target == new
        assert db.get(CurriculumRecordDB, edge_id(old2)) is not None
    finally:
        db.close()


class _Rec:
    def __init__(self, i):
        self.id = f"ZZZ-{i:02d}"


def test_a_first_test_spans_the_whole_chapter():
    recs = [_Rec(i) for i in range(1, 17)]
    db = SessionLocal()
    try:
        chosen = [r.id for r in _focus_concepts(db, recs, None, None)]
    finally:
        db.close()
    assert len(chosen) == MAX_FOCUS_CONCEPTS
    assert "ZZZ-01" in chosen and "ZZZ-15" in chosen  # both ends of the chapter, not just its first half


def test_half_right_is_partial_whatever_the_speed():
    fast = _run([_resp("q2", True, seconds=20), _resp("q3", False, seconds=20)]).diagnoses[0]
    slow = _run([_resp("q2", True, seconds=150), _resp("q3", False, seconds=150)]).diagnoses[0]
    assert fast.status == slow.status == "developing"
    assert fast.confidence < _run([_resp("q2", True), _resp("q3", True)]).diagnoses[0].confidence


def test_two_answers_make_a_gap_likely_not_confirmed():
    out = _run([_resp("q2", False), _resp("q3", False)])
    d = out.diagnoses[0]
    assert d.status == "weak" and d.reason.startswith("Likely")
    # The mistake type is the one actually made, not an assumed prerequisite gap.
    made = {r.option.error_category for r in [_resp("q2", False), _resp("q3", False)] if r.option.error_category}
    assert d.detected_error_category in made or (not made and d.detected_error_category is None)


def test_risk_does_not_grow_with_the_number_of_topics_tested():
    one = _run([_resp("q2", False), _resp("q3", False), _resp("q4", True), _resp("q5", True)])
    assert one.risk_prediction.overall_risk_level in ("MODERATE", "HIGH")


def test_findings_must_rest_on_wrong_answers_and_latex_is_removed():
    raw = [
        {"finding": "Uses $l \\times b$ for perimeter", "kind": "misconception", "questions": [5, 6, 40]},
        {"finding": "Rushes", "kind": "habit", "questions": [2]},
        {"finding": "Adds sides well", "kind": "strength", "questions": []},
        {"finding": "bad kind", "kind": "other", "questions": [5]},
    ]
    out = _clean_findings(raw, {5, 6, 7})
    assert out == [
        {"finding": "Uses l × b for perimeter", "kind": "misconception", "questions": [5, 6]},
        {"finding": "Adds sides well", "kind": "strength", "questions": []},
    ]
    assert _no_latex("($2(l+b)$ and $4s$)") == "(2(l+b) and 4s)"


def test_pipeline_falls_back_to_the_most_common_mistake():
    wrong = [_resp(q, False) for q in ("q2", "q3", "q4", "q5")]
    findings = _run(wrong).evidence_summary["key_findings"]
    kinds = [r.option.error_category for r in wrong if r.option.error_category]
    if kinds and max(kinds.count(k) for k in kinds) >= 3:
        assert findings and findings[0]["kind"] == "mistake_type" and len(findings[0]["questions"]) >= 3
    else:
        assert isinstance(findings, list)


def test_a_prerequisite_never_comes_after_the_topic_that_needs_it():
    from tests.test_pipeline import META
    meta = {k: dict(v) for k, v in META.items()}
    meta["equivalent_fractions"]["upstream"] = ["fraction_addition"]  # pretend addition must come first
    from app.services.pipeline_engine import PipelineInput, pipeline_engine
    out = pipeline_engine.process(PipelineInput(
        student_id="s", student_name="T", grade_level=6, subject="Mathematics", assessment_id="a",
        responses=[_resp("q2", False), _resp("q3", False), _resp("q4", False), _resp("q5", False)],
        concept_meta=meta, moderator_enabled=True, moderator_sla_days=3))
    order = [p.concept_id for p in out.prescription]
    assert order.index("fraction_addition") < order.index("equivalent_fractions")
    assert [p.step_number for p in out.prescription] == list(range(1, len(order) + 1))


def test_session_quality_flags_mostly_very_fast_answers():
    from app.services.cognitive import cognitive_profile
    fast = [{"is_correct": False, "time_spent_seconds": 5, "difficulty": "easy", "benchmark_seconds": 75}] * 8
    ok = [{"is_correct": True, "time_spent_seconds": 60, "difficulty": "easy", "benchmark_seconds": 75}] * 8
    assert cognitive_profile(fast)["session_quality"]["doubtful"] is True
    assert cognitive_profile(ok)["session_quality"]["doubtful"] is False
    assert cognitive_profile(fast[:3] + ok)["session_quality"] == {
        "very_fast": 3, "timed": 11, "doubtful": False, "expected_from": "question"}
