import secrets
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import SlidingWindowLimiter
from app.data.seed_data import QUESTIONS_DB
from app.models.db_models import AssessmentSessionDB, CurriculumRecordDB, DiagnosticReportDB
from app.models.schemas import ErrorCategory, Question, QuestionOption
from app.services.ai_content import write_test
from app.services.gemini_service import gemini_service
from app.services.graph import DEPENDENCY_RELATIONS, canonical_id, chapter_concepts, parse_edge, record_prefix
from app.services.question_bank import bank_questions, canonical

BLUEPRINT_COUNTS = [
    ("basic_understanding", 5, "easy"),
    ("concept_application", 5, "medium"),
    ("conceptual_reasoning", 4, "medium"),
    ("prerequisite_understanding", 4, "easy"),
    ("higher_order_thinking", 2, "hard"),
]

CATEGORY_LABELS = {
    "basic_understanding": "Basic Understanding",
    "concept_application": "Concept Application",
    "conceptual_reasoning": "Conceptual Reasoning",
    "prerequisite_understanding": "Prerequisite Understanding",
    "higher_order_thinking": "Higher-Order Thinking",
}

# A diagnosis needs two answers per concept, and 16 of the 20 questions are on the chosen concepts.
MAX_FOCUS_CONCEPTS = 8
# The 4 prerequisite questions cover at most this many prerequisite concepts (two answers each).
MAX_PREREQ_CONCEPTS = 2

# Each test with new questions spends several Gemini calls from the shared quota, so cap it per user.
fresh_test_limiter = SlidingWindowLimiter(settings.AI_FRESH_TESTS_PER_HOUR, 3600)


def _concept_dict(rec: CurriculumRecordDB, chapter_id: Optional[str], subject: str, grade: int) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "name": rec.name,
        "description": rec.description or rec.name,
        "chapter_id": rec.chapter_id or chapter_id,
        "subject": rec.subject or subject,
        "grade": rec.class_level or grade,
    }


def _real_question_counts(db: Session, concept_ids: List[str]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    wanted = set(concept_ids)
    for q in bank_questions(db, sorted(wanted)):
        counts[q.concept_id] = counts.get(q.concept_id, 0) + 1
    for q in QUESTIONS_DB.values():
        cid = canonical(q).concept_id
        if cid in wanted:
            counts[cid] = counts.get(cid, 0) + 1
    return counts


def _latest_statuses(db: Session, user_id: Optional[str]) -> Dict[str, str]:
    """The student's most recent result for every concept they have been assessed on."""
    if not user_id:
        return {}
    latest: Dict[str, str] = {}
    rows = (
        db.query(DiagnosticReportDB.diagnoses_matrix)
        .filter(DiagnosticReportDB.student_id == user_id)
        .order_by(DiagnosticReportDB.created_at.desc())
        .limit(30)
    )
    for (matrix,) in rows:
        for d in matrix or []:
            if isinstance(d, dict) and d.get("concept_id"):
                latest.setdefault(d["concept_id"], d.get("status") or "")
    return latest


def _focus_concepts(
    db: Session, recs: List[CurriculumRecordDB], user_id: Optional[str], prefer: Optional[List[str]]
) -> List[CurriculumRecordDB]:
    """
    The chapter concepts one test covers. A 20-question test can give two answers each to about eight concepts,
    so a long chapter is covered over successive diagnostics: concepts the student has not been assessed on come
    first, then the ones not yet mastered, and concepts that have real questions are preferred within each group.
    A retake (prefer) tests the same concepts as the diagnostic it is compared with.
    """
    if len(recs) <= MAX_FOCUS_CONCEPTS:
        return recs
    wanted = [r for r in recs if prefer and r.id in set(prefer)]
    if len(wanted) >= 2:
        return wanted[:MAX_FOCUS_CONCEPTS]
    real = _real_question_counts(db, [r.id for r in recs])
    status = _latest_statuses(db, user_id)

    def rank(r: CurriculumRecordDB) -> int:
        has_real = real.get(r.id, 0) >= 2
        st = status.get(r.id)
        if st is None:
            return 0 if has_real else 2
        if st != "mastered":
            return 1 if has_real else 3
        return 4 if has_real else 5

    chosen = sorted(recs, key=lambda r: (rank(r), r.id))[:MAX_FOCUS_CONCEPTS]
    return sorted(chosen, key=lambda r: r.id)


def _resolve_chapter_concepts(
    db: Session,
    chapter_id: Optional[str],
    concept_id: Optional[str],
    grade: int,
    subject: str,
    user_id: Optional[str] = None,
    prefer_concept_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Resolves the concepts to test and their prerequisites from the CIG (the only concept database)."""
    target_concepts: List[Dict[str, Any]] = []
    chapter_total = 0

    concept_id = canonical_id(concept_id)
    if concept_id:
        rec = db.query(CurriculumRecordDB).filter_by(id=concept_id, record_type="concept").first()
        if rec:
            target_concepts.append(_concept_dict(rec, chapter_id, subject, grade))
            chapter_total = 1

    if chapter_id and not target_concepts:
        recs = chapter_concepts(db, chapter_id)
        chapter_total = len(recs)
        for r in _focus_concepts(db, recs, user_id, prefer_concept_ids):
            target_concepts.append(_concept_dict(r, chapter_id, subject, grade))

    if not target_concepts:
        raise HTTPException(status_code=409, detail="This chapter has no topics yet. Ask your teacher to add them.")

    # Prerequisites: only CIG edges that mean "learn the source first" (cross-grade and cross-chapter included).
    target_ids = {c["id"] for c in target_concepts}
    prereq_ids: List[str] = []
    for st, relation in db.query(CurriculumRecordDB.source_or_target, CurriculumRecordDB.relation).filter(
        CurriculumRecordDB.record_type == "edge"
    ):
        parsed = parse_edge(st)
        if (
            parsed and (relation or "") in DEPENDENCY_RELATIONS
            and parsed[1] in target_ids and parsed[0] not in target_ids and parsed[0] not in prereq_ids
        ):
            prereq_ids.append(parsed[0])

    prereq_concepts: List[Dict[str, Any]] = []
    if prereq_ids:
        real = _real_question_counts(db, prereq_ids)
        own_prefixes = {record_prefix(t) for t in target_ids}
        pre_recs = db.query(CurriculumRecordDB).filter(
            CurriculumRecordDB.id.in_(prereq_ids), CurriculumRecordDB.record_type == "concept"
        ).all()
        # Prerequisites with real questions first, then ones from earlier grades or other chapters.
        pre_recs.sort(key=lambda r: (real.get(r.id, 0) < 2, record_prefix(r.id) in own_prefixes, r.id))
        for pre_rec in pre_recs[:MAX_PREREQ_CONCEPTS]:
            prereq_concepts.append(_concept_dict(pre_rec, pre_rec.chapter_id, subject, max(1, grade - 1)))

    if not prereq_concepts:
        # No prerequisite in the graph: the 4 prerequisite questions check the first target concept's basics.
        prereq_concepts = [target_concepts[0]]

    return {
        "target_concepts": target_concepts,
        "prerequisite_concepts": prereq_concepts,
        "chapter_concept_count": chapter_total,
    }


def _build_generated_question(
    idx: int,
    cat_idx: int,
    concept: Dict[str, Any],
    category: str,
    difficulty: str,
    subject: str,
    grade: int,
    chapter_id: Optional[str]
) -> Question:
    """Builds a unique, misconception-tagged question mapped to a CIG concept_id."""
    cid = concept["id"]
    cname = concept["name"]
    desc = (concept.get("description") or cname).strip()
    cat_label = CATEGORY_LABELS.get(category, "Concept Application")
    qid = f"diag_gen_{cid}_{category}_{idx}"

    is_science = "science" in subject.lower()

    science_lenses = [
        "Observation & Curiosity",
        "Asking Questions & Forming Hypotheses",
        "Designing Fair Tests & Experiments",
        "Recording & Interpreting Evidence",
        "Connecting Science to Everyday Life",
    ]
    math_lenses = [
        "Core Definition & Properties",
        "Visual Models & Representations",
        "Step-by-Step Procedural Accuracy",
        "Detecting & Fixing Common Errors",
        "Real-World Problem Solving",
    ]
    lens = (science_lenses if is_science else math_lenses)[cat_idx % 5]

    if category == "basic_understanding":
        prompts = [
            f"[{cat_label} • {lens}] What is the primary goal of '{cname}' in Class {grade} {subject}?",
            f"[{cat_label} • {lens}] Which statement accurately describes a key principle of '{cname}'?",
            f"[{cat_label} • {lens}] When first learning '{cname}', which foundational idea should you remember?",
            f"[{cat_label} • {lens}] How does '{cname}' help us make sense of problems in {subject}?",
            f"[{cat_label} • {lens}] Which example best illustrates '{cname}' in an everyday Class {grade} context?",
        ]
        corrects = [
            f"It builds structured understanding of {cname} using clear evidence and core principles.",
            f"It connects careful observation and core rules to explain how {cname} works.",
            "It emphasizes understanding why each step works rather than memorizing answers.",
            f"It provides a systematic way to test ideas and verify results in {subject}.",
            f"Applying {cname} step-by-step to explain or check a real-world situation.",
        ]
    elif category == "prerequisite_understanding":
        prompts = [
            f"[{cat_label} • {lens}] Before tackling '{cname}', which foundational skill must be checked first?",
            f"[{cat_label} • {lens}] Why is verifying prerequisite ideas essential before solving '{cname}' tasks?",
            f"[{cat_label} • {lens}] A learner struggles with '{cname}' due to a missing earlier skill. Which habit fixes this?",
            f"[{cat_label} • {lens}] Which baseline check ensures you are ready for '{cname}'?",
        ]
        corrects = [
            f"Confirming basic definitions, units, and relationships needed for {cname}.",
            f"Because gaps in earlier concepts cause predictable errors when scaling up to {cname}.",
            "Reviewing the underlying foundational rule with a simple concrete example first.",
            "Checking that all starting quantities and conditions are clearly identified.",
        ]
    elif category == "conceptual_reasoning":
        prompts = [
            f"[{cat_label} • {lens}] A classmate claims a shortcut always works for '{cname}' without checking conditions. How do you evaluate this?",
            f"[{cat_label} • {lens}] Two students get different answers on a '{cname}' task. What is the best way to find who is right?",
            f"[{cat_label} • {lens}] If one condition in a '{cname}' problem changes, what should you expect?",
            f"[{cat_label} • {lens}] Why is explaining 'why' as important as getting the final answer in '{cname}'?",
        ]
        corrects = [
            f"Test the shortcut against {cname} principles to check whether the condition actually holds.",
            f"Compare each student's intermediate steps against the core rule of {cname}.",
            "Re-evaluate the relationship because changing conditions can alter the outcome.",
            f"Strong reasoning ensures you can transfer {cname} to unfamiliar problems accurately.",
        ]
    elif category == "higher_order_thinking":
        prompts = [
            f"[{cat_label} • {lens}] In a multi-step Class {grade} {subject} challenge combining '{cname}' with real-world constraints, what is the strongest approach?",
            f"[{cat_label} • {lens}] Suppose an experiment or calculation in '{cname}' gives an unexpected result. What should a good problem-solver do next?",
        ]
        corrects = [
            "Decompose the challenge into prerequisite sub-steps, test each constraint, and verify the final result.",
            "Inspect the assumptions, check for hidden variables or step errors, and re-test systematically.",
        ]
    else:
        prompts = [
            f"[{cat_label} • {lens}] When applying '{cname}' to a Class {grade} {subject} task, which step prevents the most common mistake?",
            f"[{cat_label} • {lens}] During a hands-on '{cname}' activity, what should you check before recording your final conclusion?",
            f"[{cat_label} • {lens}] Which action shows accurate application of '{cname}' in practice?",
            f"[{cat_label} • {lens}] If a problem in '{cname}' involves multiple pieces of data, how should you organize them?",
            f"[{cat_label} • {lens}] What is the smartest way to double-check your solution on a '{cname}' question?",
        ]
        corrects = [
            f"Aligning variables/units carefully and checking each step against {cname} principles.",
            f"Confirming that your observations and intermediate steps match the rules of {cname}.",
            f"Applying the {cname} method consistently while keeping track of units and conditions.",
            f"List the knowns and unknowns clearly, then apply {cname} one step at a time.",
            "Plug your result back into the original scenario to verify it makes logical sense.",
        ]

    prompt = prompts[cat_idx % len(prompts)]
    correct_text = corrects[cat_idx % len(corrects)]

    distractor_sets = [
        (
            "Memorize only the final keyword without checking how it applies.",
            "Ignore units, conditions, or earlier foundational steps.",
            "Guess quickly based on whichever phrase looks longest.",
        ),
        (
            "Combine unrelated numbers or facts directly without checking rules.",
            "Reverse the cause-and-effect or numerator-and-denominator order.",
            "Skip verification steps to finish as fast as possible.",
        ),
        (
            "Assume every problem uses the exact same shortcut regardless of context.",
            "Change the given problem values to make an easy answer fit.",
            "Copy a pattern from an unrelated chapter without checking.",
        ),
    ]
    d1, d2, d3 = distractor_sets[(idx - 1) % len(distractor_sets)]

    # Rotate correct option position (A, B, C, D) across questions
    raw_opts = [
        (correct_text, True, None, None, f"Demonstrates sound {cat_label.lower()} ({lens}) in {cname}."),
        (d1, False, ErrorCategory.PREREQUISITE_CONCEPT_GAP, f"ERR_PREREQ_{cid.upper()[:10]}", "Skipped prerequisite verification step."),
        (d2, False, ErrorCategory.MISCONCEPTION_REPRESENTATION, f"ERR_MISCON_{cid.upper()[:10]}", "Conceptual representation or inversion error."),
        (d3, False, ErrorCategory.IMPULSIVE_GUESS, f"ERR_IMPULSE_{cid.upper()[:10]}", "Impulsive heuristic without validation."),
    ]
    # Random order: a fixed rotation made the correct position predictable from the question number.
    rotated = list(raw_opts)
    secrets.SystemRandom().shuffle(rotated)

    keys = ["A", "B", "C", "D"]
    options: List[QuestionOption] = []
    correct_opt_id = f"{qid}_a"
    for k_idx, (txt, is_corr, err_cat, err_code, rat) in enumerate(rotated):
        opt_id = f"{qid}_{keys[k_idx].lower()}"
        if is_corr:
            correct_opt_id = opt_id
        options.append(
            QuestionOption(
                id=opt_id,
                key=keys[k_idx],
                text=txt,
                is_correct=is_corr,
                error_category=err_cat,
                error_code=err_code,
                rationale=rat,
            )
        )

    return Question(
        id=qid,
        concept_id=cid,
        concept_name=cname,
        chapter_id=chapter_id,
        title=f"Q{idx}: {lens} ({cat_label})",
        prompt=prompt,
        text=prompt,
        options=options,
        correct_option_id=correct_opt_id,
        difficulty=difficulty,
        category=category,
        benchmark_seconds=75 if difficulty == "easy" else (110 if difficulty == "medium" else 140),
        solution_steps=[
            f"Focus lens: {lens} within {cname}.",
            f"Verify core principle: {desc[:110]}.",
            f"Correct choice: {correct_text}",
        ],
    )


def _used_prompts(db: Session, user_id: Optional[str], chapter_id: Optional[str], concept_id: Optional[str]) -> List[str]:
    """Questions this student, or anyone recently on the same chapter or topic, has already been given."""
    base = db.query(AssessmentSessionDB.questions).order_by(AssessmentSessionDB.created_at.desc())
    same = base.filter(AssessmentSessionDB.chapter_id == chapter_id, AssessmentSessionDB.concept_id == concept_id)
    rows = same.filter(AssessmentSessionDB.user_id == user_id).limit(5).all() + same.limit(25).all()
    prompts: Dict[str, None] = {}
    for (questions,) in rows:
        for q in questions or []:
            if q.get("prompt") and not str(q.get("id", "")).startswith("diag_gen_"):
                prompts[q["prompt"]] = None
    return list(prompts)


def _fresh_questions(
    db: Session, targets: List[Dict[str, Any]], prereqs: List[Dict[str, Any]], pick_concept, grade: int, subject: str,
    user_id: Optional[str], chapter_id: Optional[str], concept_id: Optional[str],
) -> tuple:
    """New Gemini-written questions for this one test: ({slot: question}, {slot: planned concept id})."""
    if not (settings.AI_FRESH_QUESTIONS and gemini_service.api_key and user_id):
        return {}, {}
    if not fresh_test_limiter.check_and_hit(user_id):
        return {}, {}
    plan: List[Dict[str, Any]] = []
    given: Dict[str, int] = {}
    for category, count, default_diff in BLUEPRINT_COUNTS:
        pool = prereqs if category == "prerequisite_understanding" else targets
        for i in range(count):
            c = pick_concept(pool, given)
            given[c["id"]] = given.get(c["id"], 0) + 1
            last_hot = category == "higher_order_thinking" and i == count - 1
            plan.append({"concept": c, "category": category, "difficulty": "advanced" if last_hot else default_diff})
    avoid = _used_prompts(db, user_id, chapter_id, concept_id)
    db.commit()  # nothing is pending: this hands the connection back while Gemini writes
    return write_test(plan, grade, subject, avoid), {n: s["concept"]["id"] for n, s in enumerate(plan)}


def generate_diagnostic_questions(
    db: Session,
    mode: str = "chapter",
    grade: int = 6,
    subject: str = "Mathematics",
    chapter_id: Optional[str] = None,
    concept_id: Optional[str] = None,
    user_id: Optional[str] = None,
    prefer_concept_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Builds a diagnostic mapped to CIG concepts & prerequisites following the 5/5/4/4/2 category blueprint.
    New questions written by Gemini for this one test come first (AI_FRESH_QUESTIONS). Where there are none,
    real bank questions fill the blueprint; generic template questions only fill the slots that real
    questions cannot. A chapter diagnostic never has fewer than MIN_DIAGNOSTIC_QUESTIONS questions.
    """
    concept_id = canonical_id(concept_id)
    resolved = _resolve_chapter_concepts(db, chapter_id, concept_id, grade, subject, user_id, prefer_concept_ids)
    target_concepts = resolved["target_concepts"]
    prereq_concepts = resolved["prerequisite_concepts"]

    target_only = {c["id"] for c in target_concepts}
    prereq_only = {c["id"] for c in prereq_concepts} - target_only
    target_ids = target_only | prereq_only

    # Real questions first: the hand-written fraction set, then the question bank (teacher- and AI-written).
    real: List[Question] = [q for q in map(canonical, QUESTIONS_DB.values()) if q.concept_id in target_ids]
    seen_ids = {q.id for q in real}
    for q in bank_questions(db, sorted(target_ids)):
        if q.id not in seen_ids:
            seen_ids.add(q.id)
            real.append(q if q.chapter_id else q.model_copy(update={"chapter_id": chapter_id}))

    # Shuffle, then order so concepts take turns: every concept gets evidence before any gets a third question.
    rng = secrets.SystemRandom()
    rng.shuffle(real)
    turn: Dict[str, int] = {}
    order = []
    for q in real:
        turn[q.concept_id] = turn.get(q.concept_id, 0) + 1
        order.append((turn[q.concept_id], len(order), q))
    real = [q for _, _, q in sorted(order, key=lambda t: (t[0], t[1]))]

    used: set = set()

    def take(category: str, planned: Optional[str] = None) -> Optional[Question]:
        """Best unused real question for a slot: right kind of concept, same category when possible."""
        wants_prereq = category == "prerequisite_understanding"
        fits = [q for q in real if q.id not in used and (q.concept_id in prereq_only) == wants_prereq]
        if not fits and not prereq_only:
            fits = [q for q in real if q.id not in used]
        if not fits:
            return None
        fits = [q for q in fits if q.concept_id == planned] or fits
        if category == "basic_understanding":
            pick = next((q for q in fits if q.category == category), None) or next(
                (q for q in fits if q.difficulty == "easy"), fits[0])
        else:
            pick = next((q for q in fits if q.category == category), fits[0])
        used.add(pick.id)
        return pick

    slots: List[tuple] = []  # (question, is_real)
    given: Dict[str, int] = {}

    def filler_concept(pool: List[Dict[str, Any]], given: Dict[str, int]) -> Dict[str, Any]:
        """A concept that already has one question gets its second first: a single answer proves nothing."""
        return min(pool, key=lambda c: (0 if given.get(c["id"], 0) == 1 else 1, given.get(c["id"], 0)))

    fresh, planned = _fresh_questions(
        db, target_concepts, prereq_concepts, filler_concept, grade, subject, user_id, chapter_id, concept_id)

    q_counter = 1
    for category, count, default_diff in BLUEPRINT_COUNTS:
        pool_for_cat = prereq_concepts if category == "prerequisite_understanding" else target_concepts
        for i in range(count):
            slot = q_counter - 1
            picked = fresh.get(slot) or take(category, planned.get(slot))
            if picked:
                given[picked.concept_id] = given.get(picked.concept_id, 0) + 1
                slots.append((picked.model_copy(update={"category": category}), True))
            else:
                c_obj = filler_concept(pool_for_cat, given)
                given[c_obj["id"]] = given.get(c_obj["id"], 0) + 1
                diff = "advanced" if (category == "higher_order_thinking" and i == count - 1) else default_diff
                slots.append((_build_generated_question(
                    idx=q_counter, cat_idx=i, concept=c_obj, category=category, difficulty=diff,
                    subject=subject, grade=grade, chapter_id=chapter_id,
                ), False))
            q_counter += 1

    real_count = sum(1 for _, is_real in slots if is_real)
    per_concept: Dict[str, int] = {}
    for q, is_real in slots:
        if is_real:
            per_concept[q.concept_id] = per_concept.get(q.concept_id, 0) + 1
    paired = sum(n for n in per_concept.values() if n >= 2)
    # Chapter diagnostics keep to the 15-20 question range; a single-topic check may be shorter.
    enough = settings.MIN_DIAGNOSTIC_QUESTIONS if mode == "chapter" else settings.MIN_REAL_QUESTIONS_PER_TEST
    if real_count >= max(enough, settings.MIN_REAL_QUESTIONS_PER_TEST) and paired >= 0.75 * real_count:
        # Enough real content (and at least two questions for most concepts, which a diagnosis needs):
        # a shorter test of real questions beats a padded one.
        questions = [q for q, is_real in slots if is_real]
    else:
        questions = [q for q, _ in slots]

    blueprint_summary: Dict[str, int] = {cat: 0 for cat, _, _ in BLUEPRINT_COUNTS}
    for q in questions:
        blueprint_summary[q.category] = blueprint_summary.get(q.category, 0) + 1
    return {
        "mode": mode,
        "grade": grade,
        "subject": subject,
        "chapter_id": chapter_id,
        "concept_id": concept_id,
        "total_questions": len(questions),
        "real_questions": real_count,
        "new_questions": len(fresh),
        "placeholder_questions": len(questions) - real_count if real_count < len(questions) else 0,
        "blueprint": blueprint_summary,
        "resolved_concepts": [c["id"] for c in target_concepts],
        "chapter_concept_count": resolved["chapter_concept_count"],
        "resolved_prerequisites": [c["id"] for c in prereq_concepts],
        # Full Question objects (with answers). Callers must strip answers before sending to students.
        "questions": questions,
    }
