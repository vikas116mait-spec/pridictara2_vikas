from app.data.seed_data import QUESTIONS_DB
from app.services.pipeline_engine import GradedResponse, PipelineInput, pipeline_engine, risk_level_for


def _resp(qid, correct, seconds=30, changes=0):
    q = QUESTIONS_DB[qid]
    opt = next(o for o in q.options if o.is_correct == correct)
    return GradedResponse(question=q, option=opt, is_correct=correct, time_spent_seconds=seconds, answer_changes=changes)


META = {
    "basic_fractions": {"name": "Basics", "mastery_threshold": 0.7, "downstream": ["equivalent_fractions"]},
    "equivalent_fractions": {"name": "Equivalent", "mastery_threshold": 0.75, "downstream": ["fraction_addition"]},
    "fraction_addition": {"name": "Addition", "mastery_threshold": 0.75, "downstream": []},
}


def _run(responses, **kw):
    return pipeline_engine.process(
        PipelineInput(student_id="s1", student_name="Test", grade_level=6, subject="Mathematics",
                      assessment_id="a", responses=responses, concept_meta=META,
                      moderator_enabled=True, moderator_sla_days=3, **kw)
    )


def test_single_wrong_answer_is_insufficient_evidence():
    out = _run([_resp("q1", False)])
    d = out.diagnoses[0]
    assert d.status == "insufficient_evidence"
    assert out.weak_concepts == []


def test_prerequisite_gap_detected_with_downstream_concepts():
    out = _run([_resp("q2", False), _resp("q3", False), _resp("q4", False), _resp("q5", False)])
    assert "equivalent_fractions" in out.prerequisite_gaps
    assert "fraction_addition" in out.weak_concepts and "fraction_addition" not in out.prerequisite_gaps
    assert out.prerequisite_gap_names == ["Equivalent"]
    # Prerequisite gaps come first in the plan.
    assert out.prescription[0].concept_id == "equivalent_fractions"
    assert out.prescription[0].is_prerequisite_gap
    assert out.risk_prediction.overall_risk_level == "CRITICAL"  # 1 gap*0.4 + 2 weak*0.2 = 0.8
    assert "fraction_addition" in out.risk_prediction.blocked_future_topics
    assert out.evidence_summary["error_distribution"]


def test_mastery_when_all_correct():
    out = _run([_resp("q2", True), _resp("q3", True)])
    assert out.diagnoses[0].status == "mastered"
    assert out.prescription == []
    assert out.risk_prediction.overall_risk_level == "LOW"


def test_risk_levels():
    assert risk_level_for(0.0) == "LOW"
    assert risk_level_for(0.2) == "MODERATE"
    assert risk_level_for(0.4) == "HIGH"
    assert risk_level_for(0.8) == "CRITICAL"


def test_impact_is_projected_without_history_and_measured_with_it():
    projected = _run([_resp("q2", False), _resp("q3", False)])
    assert all(i.is_projected for i in projected.learning_impact)
    measured = _run([_resp("q2", True), _resp("q3", True)], previous_scores={"equivalent_fractions": 0.2})
    impact = measured.learning_impact[0]
    assert impact.is_projected is False
    assert impact.mastery_before == 0.2 and impact.delta > 0


def test_graded_items_report_correct_option():
    out = _run([_resp("q1", False)])
    item = out.graded_items[0]
    assert item.correct_option_id == "q1_b" and item.is_correct is False


def test_projection_never_lowers_mastery_and_note_is_honest():
    out = _run([_resp("q2", True), _resp("q3", True)])
    assert all(i.mastery_after >= i.mastery_before for i in out.learning_impact)
    assert "No foundational gaps" in out.risk_prediction.longitudinal_trajectory_note


def test_low_overall_accuracy_is_never_low_risk():
    # Five wrong answers, each on a different concept: no concept has enough evidence on its own.
    meta = {f"c{i}": {"name": f"C{i}", "mastery_threshold": 0.75, "downstream": []} for i in range(5)}
    q = QUESTIONS_DB["q1"]
    wrong = next(o for o in q.options if not o.is_correct)
    responses = [
        GradedResponse(question=q.model_copy(update={"id": f"x{i}", "concept_id": f"c{i}"}), option=wrong,
                       is_correct=False, time_spent_seconds=30)
        for i in range(5)
    ]
    out = pipeline_engine.process(PipelineInput(student_id="s", student_name="T", grade_level=6, subject="M",
                                                assessment_id="a", responses=responses, concept_meta=meta,
                                                moderator_enabled=True, moderator_sla_days=3))
    assert out.weak_concepts == []
    assert out.risk_prediction.overall_risk_level == "MODERATE"
    assert "full diagnostic" in out.risk_prediction.longitudinal_trajectory_note
