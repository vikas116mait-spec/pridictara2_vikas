import secrets
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import SlidingWindowLimiter
from app.data.seed_data import QUESTIONS_DB
from app.models.db_models import AssessmentSessionDB, CurriculumRecordDB, DiagnosticReportDB
from app.models.schemas import Question
from app.services.ai_content import write_test
from app.services.gemini_service import gemini_service
from app.services.graph import (
    DEPENDENCY_RELATIONS,
    canonical_id,
    chapter_concepts,
    linked_records,
    parse_edge,
    record_prefix,
)
from app.services.question_bank import bank_questions, canonical
from app.services.question_quality import exposures, normalized, unseen

BLUEPRINT_COUNTS = [
    ("basic_understanding", 5, "easy"),
    ("concept_application", 5, "medium"),
    ("conceptual_reasoning", 4, "medium"),
    ("prerequisite_understanding", 4, "easy"),
    ("higher_order_thinking", 2, "hard"),
]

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
    preferred = set(prefer or [])
    wanted = [r for r in recs if r.id in preferred]
    if wanted:
        return wanted[:MAX_FOCUS_CONCEPTS]
    if len(recs) <= MAX_FOCUS_CONCEPTS:
        return recs
    real = _real_question_counts(db, [r.id for r in recs])
    status = _latest_statuses(db, user_id)

    def rank(r: CurriculumRecordDB) -> tuple:
        # Concepts with real questions come first: tests use only real questions, and Gemini may be unavailable,
        # so a concept without any could leave the test too short to be fair. Within each group: not yet
        # tested, then not mastered, then mastered.
        has_real = real.get(r.id, 0) >= 2
        st = status.get(r.id)
        return (0 if has_real else 1, 0 if st is None else 1 if st != "mastered" else 2)

    # Within a group, every other topic first, so one test spans the whole chapter (the start and the end of
    # "Perimeter and Area", say) instead of only its first eight topics.
    position = {r.id: i for i, r in enumerate(sorted(recs, key=lambda r: r.id))}
    chosen = sorted(recs, key=lambda r: (rank(r), position[r.id] % 2, position[r.id]))[:MAX_FOCUS_CONCEPTS]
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
    user_id: Optional[str], chapter_id: Optional[str], concept_id: Optional[str], language: str = "en",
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
    # Personal and specific: the graph's known misconceptions shape the wrong options, and the student's last
    # result on each topic tells the writer where to probe.
    ids = {s["concept"]["id"] for s in plan}
    mistakes = {cid: [r.name or r.description for r in recs] for cid, recs in linked_records(db, ids, "misconception").items()}
    status = _latest_statuses(db, user_id)
    for s in plan:
        cid = s["concept"]["id"]
        s["misconceptions"] = mistakes.get(cid, [])
        if status.get(cid) in ("weak", "developing"):
            s["student_note"] = "found this topic hard last time: make the question show exactly which step goes wrong"
        elif status.get(cid) == "mastered":
            s["student_note"] = "got this topic right last time: check that the understanding holds in a new situation"
    avoid = _used_prompts(db, user_id, chapter_id, concept_id)
    db.commit()  # nothing is pending: this hands the connection back while Gemini writes
    return write_test(plan, grade, subject, avoid, language), {n: s["concept"]["id"] for n, s in enumerate(plan)}


def generate_diagnostic_questions(
    db: Session,
    mode: str = "chapter",
    grade: int = 6,
    subject: str = "Mathematics",
    chapter_id: Optional[str] = None,
    concept_id: Optional[str] = None,
    user_id: Optional[str] = None,
    prefer_concept_ids: Optional[List[str]] = None,
    language: str = "en",
    reassessment: bool = False,
) -> Dict[str, Any]:
    """
    Builds a diagnostic mapped to CIG concepts & prerequisites following the 5/5/4/4/2 category blueprint.
    New questions written by Gemini for this one test come first (AI_FRESH_QUESTIONS); approved bank questions
    fill the rest. Only real questions are ever used: a slot with no real question is left out, so a test can be
    shorter than 20. With fewer than the minimum (MIN_REAL_QUESTIONS_PER_TEST for a chapter,
    MIN_TOPIC_TEST_QUESTIONS for one topic) no fair diagnosis is possible, and the student is told so instead.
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

    seen = exposures(db, user_id, {"grade": grade, "subject": subject}) if reassessment else None
    if seen is not None:
        real = [q for q in real if unseen(q, seen)]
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
    texts = set()

    def take(category: str, planned: Optional[str] = None) -> Optional[Question]:
        """Best unused real question for a slot: right kind of concept, same category when possible."""
        wants_prereq = category == "prerequisite_understanding"
        fits = [q for q in real if q.id not in used and normalized(q.prompt) not in texts and (q.concept_id in prereq_only) == wants_prereq]
        if not fits and not prereq_only:
            fits = [q for q in real if q.id not in used and normalized(q.prompt) not in texts]
        if not fits:
            return None
        fits = [q for q in fits if q.concept_id == planned] or fits
        # Concepts take turns: a concept gets another question only when none has fewer, so the slot's category
        # never leaves a concept with a single answer (which proves nothing) while another gets a third.
        fewest = min(given.get(q.concept_id, 0) for q in fits)
        fits = [q for q in fits if given.get(q.concept_id, 0) == fewest]
        if category == "basic_understanding":
            pick = next((q for q in fits if q.category == category), None) or next(
                (q for q in fits if q.difficulty == "easy"), fits[0])
        else:
            pick = next((q for q in fits if q.category == category), fits[0])
        used.add(pick.id)
        return pick

    questions: List[Question] = []
    given: Dict[str, int] = {}

    def filler_concept(pool: List[Dict[str, Any]], given: Dict[str, int]) -> Dict[str, Any]:
        """A concept that already has one question gets its second first: a single answer proves nothing."""
        return min(pool, key=lambda c: (0 if given.get(c["id"], 0) == 1 else 1, given.get(c["id"], 0)))

    fresh, planned = _fresh_questions(
        db, target_concepts, prereq_concepts, filler_concept, grade, subject, user_id, chapter_id, concept_id, language)

    q_counter = 1
    for category, count, _difficulty in BLUEPRINT_COUNTS:
        for _ in range(count):
            slot = q_counter - 1
            picked = fresh.get(slot)
            if (not picked or picked.id in used or normalized(picked.prompt) in texts
                    or (seen is not None and not unseen(picked, seen))):
                picked = take(category, planned.get(slot))
            if picked:
                used.add(picked.id)
                texts.add(normalized(picked.prompt))
                given[picked.concept_id] = given.get(picked.concept_id, 0) + 1
                questions.append(picked.model_copy(update={"category": category}))
            q_counter += 1

    needed = settings.MIN_REAL_QUESTIONS_PER_TEST if mode == "chapter" else settings.MIN_TOPIC_TEST_QUESTIONS
    if len(questions) < needed:
        what = "chapter" if mode == "chapter" else "topic"
        raise HTTPException(
            status_code=409,
            detail=(f"This {what} doesn't have enough checked questions yet for a fair skill check "
                    f"({len(questions)} of the {needed} needed). Try another {what}, or ask your teacher to add "
                    "or approve questions for it."),
        )

    covered = {q.concept_id for q in questions}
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
        "real_questions": len(questions),
        "new_questions": len(fresh),
        "blueprint": blueprint_summary,
        # Only concepts that actually got a question: a concept with none in this test was not tested.
        "resolved_concepts": [c["id"] for c in target_concepts if c["id"] in covered],
        "chapter_concept_count": resolved["chapter_concept_count"],
        # A topic with no prerequisite in the graph has its own basics checked instead; it is not its own prerequisite.
        "resolved_prerequisites": [c["id"] for c in prereq_concepts if c["id"] in covered and c["id"] not in target_only],
        # Full Question objects (with answers). Callers must strip answers before sending to students.
        "questions": questions,
    }
