"""Single source of truth for looking up questions, grading answers and hiding answer keys."""

import secrets
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.data.sample_skills import SAMPLE_SKILLS
from app.data.seed_data import LEARNING_MODULES_DB, QUESTIONS_DB, REASSESSMENT_QUESTIONS_DB
from app.models.db_models import CurriculumRecordDB, QuestionDB
from app.models.schemas import PublicQuestion, Question, QuestionOption
from app.services.answer_check import validation_issue
from app.services.graph import canonical_id, seed_alias_of
from app.services.question_quality import normalized

DIFFICULTIES = ("easy", "medium", "hard", "advanced")

# Display names for the CIG concepts the hand-written fraction content belongs to.
_CANONICAL_NAMES = {
    "FRC-02": "Fraction as part of a whole",
    "FRC-09": "Concept of equivalent fractions",
    "FRC-17": "Addition of unlike fractions via LCM",
    "FRC-20": "Multi-step fraction word problems",
}


def canonical(q: Question) -> Question:
    """The question with its concept expressed as a CIG concept id (hand-written fraction content used its own ids)."""
    cid = canonical_id(q.concept_id)
    if cid == q.concept_id:
        return q
    return q.model_copy(update={
        "concept_id": cid,
        "concept_name": _CANONICAL_NAMES.get(cid, q.concept_name),
        "chapter_id": q.chapter_id or "CH07_FRC",
    })


_rng = secrets.SystemRandom()


def to_public(q: Question, shuffle: bool = True, *, diagnostic: bool = False) -> dict:
    """
    Student-facing view of a question: no answer key, rationale or error taxonomy.
    Options are shuffled and relabelled A-D on every delivery, so the correct answer's position carries no
    information. Grading is by option id, so the order shown never matters to the server.
    """
    options = list(q.options)
    if shuffle:
        _rng.shuffle(options)
    letters = "ABCDEFGH"
    result = PublicQuestion(
        id=q.id,
        concept_id=q.concept_id,
        concept_name=q.concept_name,
        chapter_id=q.chapter_id,
        title=q.title,
        prompt=q.prompt,
        text=q.text or q.prompt,
        options=[{"id": o.id, "key": letters[i], "text": o.text} for i, o in enumerate(options)],
        difficulty=q.difficulty,
        category=q.category,
        benchmark_seconds=q.benchmark_seconds,
    ).model_dump()
    if diagnostic:
        result.pop("difficulty")
        result["title"] = q.concept_name
    return result


def question_from_db(dq: QuestionDB) -> Question:
    sample_skill = SAMPLE_SKILLS.get(dq.prompt) if dq.id.startswith("q_smp_") else None
    return Question(
        id=dq.id,
        concept_id=dq.concept_id,
        concept_name=dq.concept_name,
        chapter_id=dq.chapter_id,
        title=dq.title,
        prompt=dq.prompt,
        options=[QuestionOption(**o) if isinstance(o, dict) else o for o in (dq.options or [])],
        difficulty=dq.difficulty or "medium",
        category=dq.category or "concept_application",
        bloom_level=dq.bloom_level or dq.suggested_level or sample_skill,
        bloom_source="teacher" if dq.bloom_level else "gemini" if dq.suggested_level else "suggested",
        learning_objective=dq.learning_objective,
        benchmark_seconds=dq.benchmark_seconds or 120,
        solution_steps=dq.solution_steps or [],
    )


def question_to_db(q: Question) -> QuestionDB:
    return QuestionDB(
        id=q.id,
        concept_id=q.concept_id,
        concept_name=q.concept_name,
        chapter_id=q.chapter_id,
        title=q.title,
        prompt=q.prompt,
        difficulty=q.difficulty,
        category=q.category,
        benchmark_seconds=q.benchmark_seconds,
        options=[o.model_dump(mode="json") for o in q.options],
        bloom_level=q.bloom_level if q.bloom_source == "teacher" else None,
        suggested_level=q.bloom_level if q.bloom_source == "gemini" else None,
        learning_objective=q.learning_objective if q.bloom_source in ("teacher", "gemini") else None,
        solution_steps=q.solution_steps,
    )


# -------------------------------------------------------------
# Tiered practice (Easy / Medium / Hard / Advanced) per concept
# -------------------------------------------------------------
PRACTICE_CATEGORY = "practice"
SPEC_MARK = "Question "


def spec_evidence(question_id: str, option_texts: List[str]) -> str:
    """Text stored on a question's review record; the leading 'Question <id>;' is how the two are linked."""
    return f"{SPEC_MARK}{question_id}; options: {option_texts}"[:2000]


def question_specs(db: Session, concept_ids: Optional[List[str]] = None) -> Dict[str, CurriculumRecordDB]:
    """Review record of each bank question, keyed by question id."""
    q = db.query(CurriculumRecordDB).filter(
        CurriculumRecordDB.record_type == "assessment", CurriculumRecordDB.evidence_or_trigger.like(f"{SPEC_MARK}%")
    )
    if concept_ids is not None:
        q = q.filter(CurriculumRecordDB.source_or_target.in_(concept_ids))
    out: Dict[str, CurriculumRecordDB] = {}
    for rec in q.all():
        out[rec.evidence_or_trigger[len(SPEC_MARK):].split(";", 1)[0].strip()] = rec
    return out


def usable_status(status: Optional[str]) -> bool:
    """Whether a question with this review status may be shown to students."""
    if status == "needs_revision":
        return False
    return not (status == "draft" and settings.AI_QUESTIONS_REQUIRE_REVIEW)


def bank_questions(db: Session, concept_ids: List[str], practice: bool = False, *, verified_only: bool = False) -> List[Question]:
    """Usable bank questions for these concepts: test questions by default, practice ones with practice=True."""
    if not concept_ids:
        return []
    rows = db.query(QuestionDB).filter(QuestionDB.concept_id.in_(concept_ids)).order_by(QuestionDB.id).all()
    specs = question_specs(db, concept_ids)
    out = []
    concepts = {r.id: r for r in db.query(CurriculumRecordDB).filter(
        CurriculumRecordDB.id.in_(concept_ids), CurriculumRecordDB.record_type == "concept")}
    for dq in rows:
        concept = concepts.get(dq.concept_id)
        if not concept or (dq.chapter_id and concept.chapter_id and dq.chapter_id != concept.chapter_id):
            continue
        if (dq.category == PRACTICE_CATEGORY) != practice:
            continue
        spec = specs.get(dq.id)
        if spec and spec.source_or_target != dq.concept_id:
            continue
        if verified_only and (spec is None or spec.status != "verified"):
            continue
        if usable_status(spec.status if spec else None):
            q = question_from_db(dq)
            if not dq.learning_objective and concept.description:
                q.learning_objective = concept.description.strip() or q.learning_objective
            if not q.chapter_id:
                q.chapter_id = concept.chapter_id
            if normalized(q.prompt) and not validation_issue(q):
                out.append(q)
    return out


def practice_set(db: Session, concept_id: str, concept_name: str) -> List[Question]:
    """
    Up to one real practice question per difficulty, easiest first: the hand-written module questions and approved
    bank practice questions. A difficulty with no real question is left out; there are no filler questions, so a
    topic with no practice yet returns an empty list.
    """
    return practice_sets(db, [concept_id]).get(concept_id, [])


def practice_sets(db: Session, concept_ids: List[str]) -> Dict[str, List[Question]]:
    """practice_set for several concepts at once, with two database queries in all rather than two per concept."""
    bank: Dict[str, List[Question]] = {}
    for q in bank_questions(db, list(dict.fromkeys(concept_ids)), practice=True):
        bank.setdefault(q.concept_id, []).append(q)
    out: Dict[str, List[Question]] = {}
    for concept_id in concept_ids:
        real: Dict[str, List[Question]] = {}
        seed_mod = LEARNING_MODULES_DB.get(seed_alias_of(concept_id) or "")
        hand_written = [canonical(q) for q in seed_mod.practice_questions] if seed_mod else []
        for q in hand_written + bank.get(concept_id, []):
            real.setdefault(q.difficulty, []).append(q)
        out[concept_id] = [_rng.choice(real[d]) for d in DIFFICULTIES if real.get(d)]
    return out


def find_question(
    db: Session, question_id: str, session_questions: Optional[Dict[str, Question]] = None
) -> Optional[Question]:
    """Look a question up in the session's question set first, then in the global banks."""
    if session_questions and question_id in session_questions:
        return session_questions[question_id]
    for bank in (QUESTIONS_DB, REASSESSMENT_QUESTIONS_DB):
        if question_id in bank:
            return bank[question_id]
    for module in LEARNING_MODULES_DB.values():
        for q in module.practice_questions:
            if q.id == question_id:
                return q
    dq = db.query(QuestionDB).filter_by(id=question_id).first()
    return question_from_db(dq) if dq else None


def find_practice_question(db: Session, question_id: str) -> Optional[Question]:
    """
    Questions that may be answered on the practice page (which reveals the answer afterwards): learning-module
    practice and approved bank practice questions. Diagnostic, reassessment and teacher-authored test questions are
    deliberately excluded so practice can never be used to look up a test's answer key.
    """
    for module in LEARNING_MODULES_DB.values():
        for q in module.practice_questions:
            if q.id == question_id:
                return canonical(q)
    dq = db.query(QuestionDB).filter_by(id=question_id, category=PRACTICE_CATEGORY).first()
    return question_from_db(dq) if dq else None


# Sent instead of an option id when the student taps "I'm not sure". It counts as not right, but is kept apart
# from wrong answers: an honest "don't know" is different evidence from a guess or a mixed-up idea.
UNSURE = "__unsure__"


def unsure_option(question: Question) -> QuestionOption:
    return QuestionOption(id=UNSURE, key="?", text="I'm not sure", is_correct=False,
                          rationale="Said they were not sure.")


def grade(question: Question, selected_option_id: str) -> Tuple[bool, QuestionOption]:
    if selected_option_id == UNSURE:
        return False, unsure_option(question)
    option = next((o for o in question.options if o.id == selected_option_id), None)
    if option is None:
        raise HTTPException(
            status_code=422,
            detail=f"Option '{selected_option_id}' does not belong to question '{question.id}'",
        )
    return option.is_correct, option


def correct_option(question: Question) -> Optional[QuestionOption]:
    return next((o for o in question.options if o.is_correct), None)
