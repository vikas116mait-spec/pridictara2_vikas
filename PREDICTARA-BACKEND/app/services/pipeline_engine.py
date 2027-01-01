from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.data.seed_data import LEARNING_MODULES_DB
from app.models.schemas import (
    ConceptMasteryScore,
    ErrorCategory,
    GradedItem,
    ImpactEvaluation,
    LearningDeliveryModule,
    PipelineResponse,
    PrescriptionItem,
    Question,
    QuestionOption,
    RiskPrediction,
    WorkedExample,
)
from app.services.cognitive import bloom_profile, is_rushed, session_quality
from app.services.gemini_service import gemini_service
from app.services.graph import seed_alias_of
from app.services.question_bank import UNSURE


@dataclass
class GradedResponse:
    """One answer, already graded on the server."""

    question: Question
    option: QuestionOption
    is_correct: bool
    time_spent_seconds: int
    answer_changes: int = 0
    ocr: Optional[Dict[str, Any]] = None
    # What the student picked first, before any change of mind (None = same as the final answer).
    first_option: Optional[QuestionOption] = None
    hint_used: bool = False

    @property
    def unsure(self) -> bool:
        return self.option.id == UNSURE

    @property
    def first_correct(self) -> bool:
        return self.first_option.is_correct if self.first_option else self.is_correct

    @property
    def rushed(self) -> bool:
        """A wrong answer given too fast to have read the question: counted as a possible guess, not as a slip."""
        return not self.is_correct and not self.unsure and is_rushed(self.time_spent_seconds, self.question.benchmark_seconds)

    @property
    def mistake_kind(self) -> Optional[ErrorCategory]:
        """The kind of mistake this wrong answer shows: the chosen option's kind, unless it was rushed."""
        if self.is_correct:
            return None
        if self.rushed:
            return ErrorCategory.IMPULSIVE_GUESS
        return self.option.error_category


@dataclass
class PipelineInput:
    student_id: str
    student_name: str
    grade_level: int
    subject: str
    assessment_id: str
    responses: List[GradedResponse]
    # concept_id -> {"name", "mastery_threshold", "downstream"}
    concept_meta: Dict[str, dict]
    moderator_enabled: bool
    moderator_sla_days: int
    # concept_id -> mastery score from the student's previous diagnostic (reassessments only)
    previous_scores: Dict[str, float] = field(default_factory=dict)
    # concept_id -> the student's latest status from earlier reports (to explain gaps by weak prerequisites)
    known_statuses: Dict[str, str] = field(default_factory=dict)
    session_id: Optional[str] = None
    # Rough-work images [{question_id, data}], read by Gemini in the same call as the reports.
    images: List[Dict[str, str]] = field(default_factory=list)
    # What the student said they find hard, in their own words (data for the report writer, never instructions).
    student_note: Optional[str] = None


# Extra prerequisite modules added for gaps that survived a retake (beyond prerequisites already measured weak).
MAX_ADDITIONAL_STEPS = 3


def risk_level_for(score: float) -> str:
    if score >= 0.7:
        return "CRITICAL"
    if score >= 0.4:
        return "HIGH"
    if score >= 0.2:
        return "MODERATE"
    return "LOW"


class IntelligencePipelineEngine:
    """
    Executes the 10-stage cognitive intelligence lifecycle on server-graded evidence:
    1. Learning evidence  2. Concept graph  3. Cognitive diagnosis  4. Risk prediction
    5. Prescription  6. Recovery path  7. Delivery  8. Impact  9. Reports  10. Moderation
    """

    def process(self, inp: PipelineInput) -> PipelineResponse:
        responses = inp.responses

        # -----------------------------------------------------
        # STAGE 1: Learning evidence
        # -----------------------------------------------------
        by_concept: Dict[str, List[GradedResponse]] = {}
        error_distribution: Dict[str, int] = {}
        for r in responses:
            by_concept.setdefault(r.question.concept_id, []).append(r)
            if r.mistake_kind:
                cat = r.mistake_kind.value
                error_distribution[cat] = error_distribution.get(cat, 0) + 1

        total = len(responses)
        correct = sum(1 for r in responses if r.is_correct)
        quality = session_quality([
            {"time_spent_seconds": r.time_spent_seconds, "unsure": r.unsure,
             "benchmark_seconds": r.question.benchmark_seconds, "difficulty": r.question.difficulty}
            for r in responses
        ])
        evidence_summary = {
            "session_quality": quality,
            "score_version": 3,
            "bloom_confirmed": bloom_profile([{"bloom_level": r.question.bloom_level, "is_correct": r.is_correct}
                                              for r in responses if r.question.bloom_source == "teacher"]),
            "bloom": bloom_profile([{"bloom_level": r.question.bloom_level, "is_correct": r.is_correct}
                                    for r in responses]),
            "total_questions": total,
            "correct_answers": correct,
            "accuracy": round(correct / max(total, 1), 2),
            "avg_time_per_question": round(sum(r.time_spent_seconds for r in responses) / max(total, 1)),
            "total_answer_revisions": sum(r.answer_changes for r in responses),
            # First attempts are kept apart from final answers: a right answer reached after changing a wrong
            # one is weaker evidence than a right first choice.
            "first_attempt_correct": sum(1 for r in responses if r.first_correct),
            "first_attempt_accuracy": round(sum(1 for r in responses if r.first_correct) / max(total, 1), 2),
            "changed_to_correct": sum(1 for r in responses if r.is_correct and not r.first_correct),
            "changed_to_incorrect": sum(1 for r in responses if not r.is_correct and r.first_correct),
            "first_choices": {
                r.question.id: r.first_option.id
                for r in responses
                if r.first_option is not None and r.first_option.id != r.option.id
            },
            "ocr_processed_steps": sum(1 for r in responses if r.ocr and r.ocr.get("status") == "success"),
            "error_distribution": error_distribution,
            # "I'm not sure" answers and hints, by question: how much help each answer had.
            "unsure_count": sum(1 for r in responses if r.unsure),
            "hint_count": sum(1 for r in responses if r.hint_used),
            "hint_ids": [r.question.id for r in responses if r.hint_used],
            "help": {r.question.id: ("unsure" if r.unsure else "hint") for r in responses if r.unsure or r.hint_used},
        }

        # -----------------------------------------------------
        # STAGES 2 & 3: Concept graph & cognitive diagnosis
        # -----------------------------------------------------
        diagnoses: List[ConceptMasteryScore] = []
        for cid, items in by_concept.items():
            meta = inp.concept_meta.get(cid) or {}
            name = meta.get("name") or items[0].question.concept_name
            threshold = meta.get("mastery_threshold", 0.75)
            downstream = list(meta.get("downstream", []))

            n = len(items)
            n_correct = sum(1 for r in items if r.is_correct)
            substantive = sum(not r.unsure for r in items)
            accuracy = n_correct / max(n, 1)
            avg_time = sum(r.time_spent_seconds for r in items) // max(n, 1)
            changes = sum(r.answer_changes for r in items)
            qids = [r.question.id for r in items]
            first_accuracy = sum(1 for r in items if r.first_correct) / max(n, 1)

            # Report the mark as earned. Timing, hints and sample size affect interpretation only.
            score = round(accuracy, 2)
            independent = {r.question.id: r for r in items if not r.unsure and not r.hint_used
                           and r.time_spent_seconds > 0 and not is_rushed(r.time_spent_seconds, r.question.benchmark_seconds)}
            clean = len(independent)
            independent_correct = sum(r.is_correct for r in independent.values())
            correct_items = [r.question for r in independent.values() if r.is_correct]
            # Demonstrate application or a higher skill, with variation across items.
            transfer = (any(q.difficulty in ("medium", "hard", "advanced") and
                            q.bloom_level in ("apply", "analyse", "evaluate", "create") for q in correct_items)
                        and (len({(q.bloom_level, q.difficulty) for q in correct_items}) >= 2
                             or independent_correct >= 3))
            errors = Counter(r.mistake_kind for r in independent.values() if not r.is_correct and r.mistake_kind)
            patterns = sorted(kind.value for kind, count in errors.items() if count >= 2)
            error_count = clean - independent_correct
            if clean < 2:
                status, evidence_status, confidence = "insufficient_evidence", "insufficient_evidence", round(0.2 + 0.1 * clean, 2)
                is_gap, err = False, None
                reason = f"Only {clean} independently timed answers for {name}. Recheck without hints before drawing conclusions."
                if substantive < n:
                    reason = f"Only {substantive} of {n} questions answered without choosing unsure. Check {name} again."
            else:
                evidence_status = "limited" if clean < 3 or quality["doubtful"] else "sufficient"
                # More answers and answers that agree (all right or all wrong) make the call surer than a split.
                agreement = abs(independent_correct / clean - 0.5) * 2
                confidence = round(min(0.80, 0.35 + min(clean, 6) * 0.07 + agreement * 0.10), 2)
                if quality["doubtful"]:
                    confidence = min(confidence, 0.45)
                # The kind of mistake actually made most often here, not an assumed one.
                err = errors.most_common(1)[0][0] if patterns else None
                sure = "Likely"
                if (accuracy >= threshold and independent_correct / clean >= threshold
                        and transfer and not quality["doubtful"]):
                    status, is_gap, err = "mastered", False, None
                    reason = f"Met the target this time ({n_correct}/{n} correct). Check again to confirm retention."
                elif accuracy >= 0.5 or error_count < 2:
                    status, is_gap = "developing", False
                    reason = (
                        f"Partially understood ({n_correct}/{n} correct, avg {avg_time}s). "
                        f"Targeted practice will build fluency in {name}."
                    )
                else:
                    status = "weak"
                    is_gap = bool(downstream)
                    if is_gap:
                        blocked_names = [inp.concept_meta.get(d, {}).get("name", d) for d in downstream]
                        reason = (
                            f"{sure} gap in a building block ({n_correct}/{n} correct): "
                            f"later topics depend on it ({', '.join(blocked_names)})."
                        )
                    else:
                        reason = f"{sure} learning gap ({n_correct}/{n} correct) in {name}."

            if status == "developing" and accuracy >= threshold:
                reason = f"Try applying {name} independently in a different question before confirming mastery."
            gap = "none"
            if status == "weak":
                gap = "confirmed" if error_count >= 3 and not quality["doubtful"] else "suspected"
            elif error_count and status != "mastered":
                gap = "suspected"
            label = {"weak": "Emerging understanding", "developing": "Developing understanding",
                     "mastered": "Demonstrated mastery", "insufficient_evidence": "Insufficient evidence"}[status]
            objective = next((r.question.learning_objective for r in items if not r.is_correct),
                             items[0].question.learning_objective)
            diagnoses.append(
                ConceptMasteryScore(
                    concept_id=cid,
                    concept_name=name,
                    score=score,
                    status=status,
                    mastery_label=label,
                    gap_status=gap,
                    transfer_evidence=transfer,
                    threshold_source=meta.get("threshold_source", "curriculum_default"),
                    learning_objective=objective,
                    bloom_levels=sorted({r.question.bloom_level for r in items if r.question.bloom_level}),
                    evidence_status=evidence_status,
                    confidence=confidence,
                    independent_question_ids=list(independent),
                    independent_correct=independent_correct,
                    mastery_threshold=threshold,
                    accuracy=round(accuracy, 2),
                    avg_time_seconds=avg_time,
                    answer_changes=changes,
                    detected_error_category=err,
                    error_patterns=patterns,
                    supporting_question_ids=qids,
                    downstream_impact=downstream,
                    prerequisite_gap=is_gap,
                    reason=reason,
                    first_attempt_accuracy=round(first_accuracy, 2),
                    mastery_rule=meta.get("mastery_rule"),
                    # The CIG's misconception library is consulted only after repeated errors on the concept:
                    # one wrong answer is never labelled a misconception.
                    candidate_misconceptions=list(meta.get("misconceptions") or [])[:3] if error_count >= 2 and status != "mastered" and not quality["doubtful"] else [],
                )
            )

        # Link each difficulty to the weak prerequisites behind it, using this test first and then what earlier
        # reports already established about the student.
        this_test = {d.concept_id: d.status for d in diagnoses}
        for d in diagnoses:
            if d.status not in ("weak", "developing"):
                continue
            for pid in (inp.concept_meta.get(d.concept_id) or {}).get("upstream", []):
                status = this_test.get(pid)
                source = "this diagnostic"
                if status is None or status == "insufficient_evidence":
                    earlier = inp.known_statuses.get(pid)
                    if earlier:
                        status, source = earlier, "an earlier diagnostic"
                if status in ("weak", "developing"):
                    d.linked_prerequisites.append({
                        "concept_id": pid,
                        "concept_name": (inp.concept_meta.get(pid) or {}).get("name", pid),
                        "status": status,
                        "source": source,
                    })
            if d.linked_prerequisites:
                names = ", ".join(p["concept_name"] for p in d.linked_prerequisites)
                d.reason += f" Likely linked to a prerequisite that is not secure yet: {names}."

        # A retake after practice that shows no real improvement needs a teacher, not more of the same.
        for d in diagnoses:
            prev = inp.previous_scores.get(d.concept_id)
            threshold = (inp.concept_meta.get(d.concept_id) or {}).get("mastery_threshold", 0.75)
            if prev is not None and prev < threshold and d.status in ("weak", "developing") and d.score - prev < 0.10:
                d.persistent_gap = True
                d.reason += " This gap is still open after practice: teacher support is recommended."

        # Prioritise: prerequisite gaps, then weak concepts, then wider downstream impact, then lowest score.
        diagnoses.sort(key=lambda d: (not d.prerequisite_gap, d.status != "weak", -len(d.downstream_impact), d.score))
        for rank, d in enumerate(diagnoses, start=1):
            d.priority_rank = rank

        weak = [d for d in diagnoses if d.status == "weak"]
        gaps = [d for d in weak if d.prerequisite_gap]

        # -----------------------------------------------------
        # STAGE 4: Risk prediction
        # -----------------------------------------------------
        blocked = sorted({t for d in gaps for t in d.downstream_impact})
        blocked_names = [inp.concept_meta.get(t, {}).get("name", t) for t in blocked]
        # Risk is the share of the tested topics that are weak (building blocks count more), blended with the
        # overall score, so it does not grow just because more topics were tested.
        judged = [d for d in diagnoses if d.status != "insufficient_evidence"]
        weak_share = (len(gaps) + 0.6 * (len(weak) - len(gaps))) / max(len(judged), 1)
        risk_score = round(min(1.0, 0.6 * weak_share + 0.4 * (1 - evidence_summary["accuracy"])), 2) if judged else 0.0
        # Very low overall accuracy is a warning sign even when no single concept has enough evidence yet.
        low_overall = total >= 5 and evidence_summary["accuracy"] < 0.5
        if low_overall:
            risk_score = max(risk_score, 0.2)
        risk_level = risk_level_for(risk_score)
        focus_names = [d.concept_name for d in (gaps or weak)]
        needs_recheck = quality["doubtful"] or not judged
        risk_prediction = RiskPrediction(
            needs_recheck=needs_recheck,
            overall_risk_level=risk_level,
            risk_score=risk_score,
            blocked_future_topics=blocked,
            longitudinal_trajectory_note=(
                "Use a full diagnostic without hints before relying on the risk estimate."
                if needs_recheck else f"If unaddressed, gaps in {', '.join(focus_names)} are likely to slow progress in "
                f"{', '.join(blocked_names) or 'upcoming units'}."
                if focus_names
                else (
                    "Overall accuracy was low, but no single concept has enough evidence yet: "
                    "a full diagnostic will pinpoint the gaps."
                    if low_overall
                    else "No foundational gaps detected on the topics checked this time."
                )
            ),
        )

        # -----------------------------------------------------
        # STAGES 5 & 6: Prescription & recovery path (diagnoses are already in priority order)
        # -----------------------------------------------------
        prescription: List[PrescriptionItem] = []
        on_path = set()

        def add_prerequisite_steps(d: ConceptMasteryScore) -> None:
            """Prerequisite modules go before the concept that depends on them."""
            wanted = [(p["concept_id"], p["concept_name"], False) for p in d.linked_prerequisites]
            if d.persistent_gap:
                # Still struggling after practice: step back to every prerequisite, measured weak or not.
                meta = inp.concept_meta.get(d.concept_id) or {}
                known = {pid for pid, _, _ in wanted}
                wanted += [
                    (pid, (inp.concept_meta.get(pid) or {}).get("name", pid), True)
                    for pid in meta.get("upstream", []) if pid not in known
                ]
            for pid, pname, extra in wanted:
                if pid in on_path or this_test.get(pid) == "mastered":
                    continue
                if extra and sum(1 for p in prescription if p.is_additional) >= MAX_ADDITIONAL_STEPS:
                    continue  # keep the path short enough to finish
                on_path.add(pid)
                prescription.append(
                    PrescriptionItem(
                        step_number=len(prescription) + 1,
                        concept_id=pid,
                        concept_name=pname,
                        priority="HIGH",
                        is_prerequisite_gap=True,
                        pedagogical_focus=f"Rebuild {pname} first: {d.concept_name} depends on it.",
                        recommended_duration_mins=10,
                        reason=(
                            f"Added because {d.concept_name} is still a gap after practice."
                            if extra or d.persistent_gap
                            else f"A prerequisite of {d.concept_name} that is not secure yet."
                        ),
                        is_additional=bool(extra),
                    )
                )

        for d in diagnoses:
            if d.status == "mastered":
                continue
            if d.status == "insufficient_evidence" and d.accuracy >= 1.0 and d.independent_correct:
                # A lone independent success needs no remediation. Assisted answers need a fresh check.
                continue
            if d.status in ("weak", "developing"):
                add_prerequisite_steps(d)
            if d.concept_id in on_path:
                continue
            on_path.add(d.concept_id)
            prescription.append(
                PrescriptionItem(
                    step_number=len(prescription) + 1,
                    concept_id=d.concept_id,
                    concept_name=d.concept_name,
                    priority="HIGH" if (d.prerequisite_gap or d.status == "weak") else "MEDIUM",
                    is_prerequisite_gap=d.prerequisite_gap,
                    pedagogical_focus=(
                        f"Teacher-led support for {d.concept_name}: practice alone has not closed this gap."
                        if d.persistent_gap
                        else f"Targeted review of {d.concept_name} with worked examples and micro-practice."
                    ),
                    recommended_duration_mins=10 if d.prerequisite_gap else 5,
                    reason="Still a gap after practice: ask your teacher for help with this one." if d.persistent_gap else None,
                )
            )
        # The path promises foundations first: a step that another step builds on moves in front of it.
        for _ in range(len(prescription) ** 2):
            moved = False
            for i, item in enumerate(prescription):
                upstream = set((inp.concept_meta.get(item.concept_id) or {}).get("upstream", []))
                later = next((j for j in range(i + 1, len(prescription)) if prescription[j].concept_id in upstream), None)
                if later is not None:
                    step = prescription.pop(later)
                    if not step.reason:
                        step.reason = f"Comes first: {item.concept_name} builds on it."
                    prescription.insert(i, step)
                    moved = True
                    break
            if not moved:
                break
        by_id = {d.concept_id: d for d in diagnoses}
        for n, item in enumerate(prescription, start=1):
            item.step_number = n
            diagnosis = by_id.get(item.concept_id)
            item.learning_objective = diagnosis.learning_objective if diagnosis else f"Review {item.concept_name}"
            actions = []
            if item.is_prerequisite_gap:
                actions.append("prerequisite")
            if diagnosis and diagnosis.persistent_gap:
                actions.append("teacher")
            if diagnosis and diagnosis.status == "insufficient_evidence":
                actions.append("independent_check")
            elif diagnosis and diagnosis.detected_error_category == ErrorCategory.CALCULATION_ARITHMETIC:
                actions.append("check_steps")
            elif diagnosis and diagnosis.status == "developing":
                actions.extend(["real_life", "guided_practice"])
            else:
                actions.extend(["explain", "visual", "guided_practice"])
            item.suggested_actions = actions
        recovery_path = [
            {
                "order": p.step_number,
                "concept_id": p.concept_id,
                "concept_name": p.concept_name,
                "stage": "Prerequisite Foundation" if p.is_prerequisite_gap else "Core Practice",
                "estimated_minutes": p.recommended_duration_mins,
            }
            for p in prescription
        ]

        # -----------------------------------------------------
        # STAGE 7: Learning delivery
        # -----------------------------------------------------
        learning_delivery: List[LearningDeliveryModule] = []
        for p in prescription:
            module = LEARNING_MODULES_DB.get(seed_alias_of(p.concept_id) or p.concept_id)
            if module:
                learning_delivery.append(module)
                continue
            learning_delivery.append(
                LearningDeliveryModule(
                    concept_id=p.concept_id,
                    concept_name=p.concept_name,
                    micro_explanation=(
                        f"{p.concept_name} is a building block in {inp.subject}. Review the core rule step by step "
                        "before attempting multi-step problems."
                    ),
                    worked_examples=[
                        WorkedExample(
                            problem=f"Guided Example on {p.concept_name}",
                            step_by_step=[
                                "Step 1: Identify the given quantities and units.",
                                f"Step 2: Apply the core principle of {p.concept_name}.",
                                "Step 3: Verify that no prerequisite assumptions were skipped.",
                            ],
                            solution="Verified step-by-step solution.",
                        )
                    ],
                    practice_questions=[],
                )
            )

        # -----------------------------------------------------
        # STAGE 8: Learning impact
        # Measured against the previous diagnostic when available; otherwise a labelled projection.
        # -----------------------------------------------------
        learning_impact: List[ImpactEvaluation] = []
        for d in diagnoses:
            threshold = (inp.concept_meta.get(d.concept_id) or {}).get("mastery_threshold", 0.75)
            prev = inp.previous_scores.get(d.concept_id)
            if prev is not None:
                before, after, projected = prev, d.score, False
                status_after = d.status
                prev_status = "mastered" if prev >= threshold else ("developing" if prev >= 0.5 else "weak")
                progression = f"{prev_status} -> {status_after}"
            else:
                boost = {"weak": 0.35, "developing": 0.18, "insufficient_evidence": 0.18}.get(d.status, 0.0)
                if d.status == "insufficient_evidence" and d.accuracy >= 1.0:
                    boost = 0.0
                after = max(d.score, min(0.92, round(d.score + boost, 2)))
                before, projected = d.score, True
                if boost == 0.0:
                    progression = f"{d.status} -> {d.status}"
                else:
                    progression = f"{d.status} -> {'mastered' if after >= threshold else 'developing'} (projected)"
            learning_impact.append(
                ImpactEvaluation(
                    concept_id=d.concept_id,
                    concept_name=d.concept_name,
                    mastery_before=before,
                    mastery_after=after,
                    delta=round(after - before, 2),
                    status_progression=progression,
                    is_projected=projected,
                    independent_improvement=(
                        not projected and after > before and not quality["doubtful"]
                        and len(d.independent_question_ids) >= 2
                        and d.independent_correct / len(d.independent_question_ids) > before
                    ),
                )
            )

        # -----------------------------------------------------
        # STAGE 9: Reports
        # -----------------------------------------------------
        reports = gemini_service.generate_three_tier_reports(
            student_name=inp.student_name,
            grade=inp.grade_level,
            subject=inp.subject,
            weak_concepts=[d.concept_name for d in weak],
            prerequisite_gaps=[d.concept_name for d in gaps],
            risk_level="RECHECK" if needs_recheck else risk_level,
            evidence_summary=evidence_summary,
            images=inp.images,
            wrong_answers=[
                {
                    "n": n,
                    "topic": r.question.concept_name,
                    "question": r.question.prompt,
                    "chose": "I'm not sure" if r.unsure else r.option.text,
                    "correct": next((o.text for o in r.question.options if o.is_correct), None),
                    "what_it_suggests": None if r.unsure else r.option.rationale,
                    "seconds": r.time_spent_seconds,
                    # Too fast to have read the question: weak evidence of any misconception.
                    "very_quick": r.rushed,
                    "hint_used": r.hint_used,
                }
                for n, r in enumerate(responses, start=1)
                if not r.is_correct and not r.unsure
            ],
            student_note=inp.student_note,
        )
        # The main patterns across topics; without Gemini, the kind of mistake made most often, if it recurs.
        findings = reports.key_findings
        if not findings:
            kinds: Dict[str, List[int]] = {}
            for n, r in enumerate(responses, start=1):
                if r.mistake_kind:
                    kinds.setdefault(r.mistake_kind.value, []).append(n)
            top = max(kinds.items(), key=lambda kv: len(kv[1]), default=None)
            if top and len(top[1]) >= 3:
                findings = [{"kind": "mistake_type", "error_category": top[0], "questions": top[1], "finding": ""}]
        evidence_summary["key_findings"] = findings
        # Attach what Gemini read from the rough work to the matching responses and the evidence summary.
        by_qid = {str(r.get("question_id")): r for r in reports.rough_work}
        for r in responses:
            if r.question.id in by_qid:
                r.ocr = {"status": "success", **by_qid[r.question.id]}
        evidence_summary["ocr_processed_steps"] = len(by_qid)
        if by_qid:
            evidence_summary["rough_work"] = list(by_qid.values())

        # -----------------------------------------------------
        # STAGE 10: Moderation (PRD Section 5)
        # -----------------------------------------------------
        mod_status = "PENDING_REVIEW" if inp.moderator_enabled else "AUTO_DISPATCHED"

        graded_items = []
        for r in responses:
            correct_opt = next((o for o in r.question.options if o.is_correct), None)
            graded_items.append(
                GradedItem(
                    question_id=r.question.id,
                    bloom_level=r.question.bloom_level,
                    attempts=1 + r.answer_changes,
                    concept_id=r.question.concept_id,
                    selected_option_id=r.option.id,
                    correct_option_id=correct_opt.id if correct_opt else None,
                    is_correct=r.is_correct,
                    rationale=r.option.rationale,
                    prompt=r.question.prompt,
                    concept_name=r.question.concept_name,
                    selected_text=r.option.text,
                    correct_text=correct_opt.text if correct_opt else None,
                    first_selected_option_id=r.first_option.id if r.first_option and r.first_option.id != r.option.id else None,
                    first_selected_text=r.first_option.text if r.first_option and r.first_option.id != r.option.id else None,
                    first_attempt_correct=r.first_correct,
                    time_spent_seconds=r.time_spent_seconds,
                    answer_changes=r.answer_changes,
                    unsure=r.unsure,
                    hint_used=r.hint_used,
                )
            )

        return PipelineResponse(
            student_id=inp.student_id,
            student_name=inp.student_name,
            assessment_id=inp.assessment_id,
            session_id=inp.session_id,
            graded_items=graded_items,
            evidence_summary=evidence_summary,
            # Names only: the graph's relationships are for teachers and are not sent with a student's result.
            concept_graph={"nodes": [{"id": d.concept_id, "name": d.concept_name} for d in diagnoses]},
            diagnoses=diagnoses,
            weak_concepts=[d.concept_id for d in weak],
            weak_concept_names=[d.concept_name for d in weak],
            prerequisite_gaps=[d.concept_id for d in gaps],
            prerequisite_gap_names=[d.concept_name for d in gaps],
            risk_prediction=risk_prediction,
            prescription=prescription,
            recovery_path=recovery_path,
            learning_delivery=learning_delivery,
            learning_impact=learning_impact,
            reports=reports,
            moderator_status=mod_status,
            moderator_sla_days=inp.moderator_sla_days,
        )


pipeline_engine = IntelligencePipelineEngine()
