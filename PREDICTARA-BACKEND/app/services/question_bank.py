"""Single source of truth for looking up questions, grading answers and hiding answer keys."""

import secrets
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.data.seed_data import LEARNING_MODULES_DB, QUESTIONS_DB, REASSESSMENT_QUESTIONS_DB
from app.models.db_models import CurriculumRecordDB, QuestionDB
from app.models.schemas import PublicQuestion, Question, QuestionOption
from app.services.graph import canonical_id, seed_alias_of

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


def to_public(q: Question, shuffle: bool = True) -> dict:
    """
    Student-facing view of a question: no answer key, rationale or error taxonomy.
    Options are shuffled and relabelled A-D on every delivery, so the correct answer's position carries no
    information. Grading is by option id, so the order shown never matters to the server.
    """
    options = list(q.options)
    if shuffle:
        _rng.shuffle(options)
    letters = "ABCDEFGH"
    return PublicQuestion(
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


def question_from_db(dq: QuestionDB) -> Question:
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
        solution_steps=q.solution_steps,
    )


# -------------------------------------------------------------
# Tiered practice (Easy / Medium / Hard / Advanced) per concept
# -------------------------------------------------------------
_PRACTICE_TEMPLATES = {
    "easy": (
        "Foundational Check ({name})",
        "Which foundational rule is essential before solving {name} problems?",
        [
            ("Verify representation and unit consistency first", True),
            ("Combine numbers directly without checking rules", False),
            ("Skip prerequisite checks and estimate", False),
            ("Reverse the given quantities without checking", False),
        ],
        [
            "Step 1: Recall the definition of {name}.",
            "Step 2: Ensure all representations/units match before operating.",
            "Step 3: Checking representation first is the rule that prevents the most common errors.",
        ],
    ),
    "medium": (
        "Standard Application ({name})",
        "When applying {name} to a standard problem, what is the correct intermediate step?",
        [
            ("Invert the numerator and denominator", False),
            ("Scale or transform terms proportionally while preserving equivalence", True),
            ("Drop the smaller term to simplify", False),
            ("Add numerators and denominators directly", False),
        ],
        [
            "Step 1: Identify what must remain invariant.",
            "Step 2: Apply proportional/structured transformation for {name}.",
            "Step 3: Only a proportional transformation keeps the value unchanged.",
        ],
    ),
    "hard": (
        "Multi-Step Reasoning ({name})",
        "A classmate gets an incorrect answer in {name} after skipping an intermediate check. Which diagnostic check catches the error?",
        [
            ("Check only the final digit", False),
            ("Re-verify each prerequisite step and test with a concrete benchmark value", True),
            ("Repeat the same shortcut twice", False),
            ("Change the original numbers to match the answer", False),
        ],
        [
            "Step 1: Isolate where the reasoning diverged.",
            "Step 2: Validate against a concrete benchmark case.",
            "Step 3: Re-checking each step against a concrete value catches prerequisite and procedural errors.",
        ],
    ),
    "advanced": (
        "Higher-Order Transfer ({name})",
        "In an unfamiliar real-world scenario requiring {name} and a downstream concept, which strategy is optimal?",
        [
            ("Decompose into prerequisite sub-problems, solve sequentially, and validate constraints", True),
            ("Apply a memorized single-step formula blindly", False),
            ("Ignore boundary conditions", False),
            ("Combine unrelated terms in a single step", False),
        ],
        [
            "Step 1: Map the scenario to its prerequisite components.",
            "Step 2: Solve each sub-step and verify constraints.",
            "Step 3: Decomposing and validating each part is what transfers to unfamiliar problems.",
        ],
    ),
}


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


def bank_questions(db: Session, concept_ids: List[str], practice: bool = False) -> List[Question]:
    """Usable bank questions for these concepts: test questions by default, practice ones with practice=True."""
    if not concept_ids:
        return []
    rows = db.query(QuestionDB).filter(QuestionDB.concept_id.in_(concept_ids)).order_by(QuestionDB.id).all()
    specs = question_specs(db, concept_ids)
    out = []
    for dq in rows:
        if (dq.category == PRACTICE_CATEGORY) != practice:
            continue
        spec = specs.get(dq.id)
        if usable_status(spec.status if spec else None):
            out.append(question_from_db(dq))
    return out


def practice_set(db: Session, concept_id: str, concept_name: str) -> List[Question]:
    """One practice question per difficulty: a real one from the bank where it exists, otherwise the template."""
    real: Dict[str, List[Question]] = {}
    seed_mod = LEARNING_MODULES_DB.get(seed_alias_of(concept_id) or "")
    hand_written = [canonical(q) for q in seed_mod.practice_questions] if seed_mod else []
    for q in hand_written + bank_questions(db, [concept_id], practice=True):
        real.setdefault(q.difficulty, []).append(q)
    out = []
    for template in build_tiered_practice(concept_id, concept_name):
        choices = real.get(template.difficulty)
        out.append(_rng.choice(choices) if choices else template)
    return out


def build_tiered_practice(concept_id: str, concept_name: str) -> List[Question]:
    questions = []
    for diff in DIFFICULTIES:
        title, prompt, opts, steps = _PRACTICE_TEMPLATES[diff]
        qid = f"prac_{concept_id}_{diff}"
        questions.append(
            Question(
                id=qid,
                concept_id=concept_id,
                concept_name=concept_name,
                title=title.format(name=concept_name),
                prompt=prompt.format(name=concept_name),
                options=[
                    QuestionOption(id=f"{qid}_{k.lower()}", key=k, text=text, is_correct=correct)
                    for k, (text, correct) in zip("ABCD", opts, strict=True)
                ],
                difficulty=diff,
                solution_steps=[s.format(name=concept_name) for s in steps],
            )
        )
    return questions


def _tiered_practice_question(db: Session, question_id: str) -> Optional[Question]:
    if not question_id.startswith("prac_"):
        return None
    body, _, diff = question_id[len("prac_"):].rpartition("_")
    if not body or diff not in DIFFICULTIES:
        return None
    from app.data.seed_data import CONCEPTS_DB  # local import avoids a cycle at module load
    from app.models.db_models import CurriculumRecordDB

    concept = CONCEPTS_DB.get(body)
    if concept:
        name = concept.name
    else:
        rec = (
            db.query(CurriculumRecordDB.name)
            .filter(CurriculumRecordDB.id == body, CurriculumRecordDB.record_type == "concept")
            .first()
        )
        if rec is None:
            return None  # practice only exists for real concepts
        name = rec[0]
    return next(q for q in build_tiered_practice(body, name) if q.difficulty == diff)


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
    if dq:
        return question_from_db(dq)
    return _tiered_practice_question(db, question_id)


def find_practice_question(db: Session, question_id: str) -> Optional[Question]:
    """
    Questions that may be answered on the practice page (which reveals the answer afterwards): learning-module
    practice and the tiered practice sets. Diagnostic, reassessment and teacher-authored test questions are
    deliberately excluded so practice can never be used to look up a test's answer key.
    """
    for module in LEARNING_MODULES_DB.values():
        for q in module.practice_questions:
            if q.id == question_id:
                return canonical(q)
    dq = db.query(QuestionDB).filter_by(id=question_id, category=PRACTICE_CATEGORY).first()
    if dq:
        return question_from_db(dq)
    return _tiered_practice_question(db, question_id)


def grade(question: Question, selected_option_id: str) -> Tuple[bool, QuestionOption]:
    option = next((o for o in question.options if o.id == selected_option_id), None)
    if option is None:
        raise HTTPException(
            status_code=422,
            detail=f"Option '{selected_option_id}' does not belong to question '{question.id}'",
        )
    return option.is_correct, option


def correct_option(question: Question) -> Optional[QuestionOption]:
    return next((o for o in question.options if o.is_correct), None)
