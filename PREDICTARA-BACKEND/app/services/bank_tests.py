"""Student-requested tests from verified database questions. No generative fallback."""
import secrets
from collections import Counter
from typing import Literal, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.db_models import AssessmentSessionDB
from app.models.schemas import Question
from app.services.graph import chapter_concepts
from app.services.question_bank import bank_questions

Difficulty = Literal["mixed", "easy", "medium", "hard"]
WEIGHTS = {"easy": 3, "medium": 4, "hard": 3}
LIMIT = 20


def _pool(db: Session, target: dict) -> tuple[list[Question], int]:
    chapter = target["chapter_id"]
    ids = [c.id for c in chapter_concepts(db, chapter)] if chapter else [target["concept_id"]]
    pool = []
    seen = set()
    for q in bank_questions(db, ids, verified_only=True):
        if chapter and q.chapter_id != chapter:
            continue
        level = "hard" if q.difficulty == "advanced" else q.difficulty
        text = " ".join(q.prompt.casefold().split())
        if not text or text in seen or level not in WEIGHTS:
            continue
        if len(q.options) < 2 or sum(o.is_correct for o in q.options) != 1:
            continue
        seen.add(text)
        # Preserve the original row and benchmark time. The session uses the three student labels.
        title = q.title.removesuffix("(advanced)") + "(hard)" if q.title.endswith("(advanced)") else q.title
        pool.append(q.model_copy(update={"difficulty": level, "title": title}))
    return pool, len(ids)


def _plan(pool: list[Question], difficulty: Difficulty) -> dict[str, int]:
    available = Counter(q.difficulty for q in pool)
    counts = dict.fromkeys(WEIGHTS, 0)
    if difficulty != "mixed":
        counts[difficulty] = min(LIMIT, available[difficulty])
        return counts
    # Allocate each slot to the level furthest below its share. A depleted level never blocks the rest.
    for n in range(1, min(LIMIT, len(pool)) + 1):
        choices = (k for k in WEIGHTS if counts[k] < available[k])
        level = max(choices, key=lambda k: n * WEIGHTS[k] - sum(WEIGHTS.values()) * counts[k])
        counts[level] += 1
    return counts


def _minimum(target: dict) -> int:
    return (settings.MIN_REAL_QUESTIONS_PER_TEST if target["mode"] == "chapter"
            else settings.MIN_TOPIC_TEST_QUESTIONS)


def bank_options(db: Session, target: dict) -> dict:
    pool, _ = _pool(db, target)
    return {**target, "minimum": _minimum(target), "mix": _plan(pool, "mixed"),
            "available": {level: min(LIMIT, sum(q.difficulty == level for q in pool)) for level in WEIGHTS}}


def make_bank_test(db: Session, target: dict, user_id: str, difficulty: Difficulty,
                   prefer_concept_ids: Optional[list[str]] = None) -> dict:
    pool, total_concepts = _pool(db, target)
    plan = _plan(pool, difficulty)
    n, required = sum(plan.values()), _minimum(target)
    if n < required:
        advice = "Try Mixed or choose another chapter." if difficulty != "mixed" else "Ask your teacher to approve more questions."
        raise HTTPException(409, f"Only {n} verified questions are available. This test needs {required}. {advice}")

    recent = db.query(AssessmentSessionDB.questions).filter_by(
        user_id=user_id, chapter_id=target["chapter_id"], concept_id=target["concept_id"],
    ).order_by(AssessmentSessionDB.created_at.desc()).limit(2).all()
    used = {q["id"] for (questions,) in recent for q in questions or [] if q.get("id")}
    preferred = set(prefer_concept_ids or [])
    random = secrets.SystemRandom()
    random.shuffle(pool)
    remaining = plan.copy()
    taken = Counter()
    questions = []
    for _ in range(n):
        # The report needs two answers per concept. Prefer pairs, then extend to untouched topics.
        def rank(q: Question) -> tuple:
            count = taken[q.concept_id]
            return (bool(preferred) and q.concept_id not in preferred,
                    0 if count == 1 else 1 if not count else 2, count, q.id in used)
        chosen = min((q for q in pool if remaining[q.difficulty]), key=rank)
        pool.remove(chosen)
        remaining[chosen.difficulty] -= 1
        taken[chosen.concept_id] += 1
        questions.append(chosen)
    random.shuffle(questions)
    return {**target, "source": "question_bank", "difficulty": difficulty, "difficulty_counts": plan,
            "total_questions": n, "real_questions": n, "new_questions": 0,
            "blueprint": dict(Counter(q.category for q in questions)), "resolved_concepts": list(taken),
            "chapter_concept_count": total_concepts, "resolved_prerequisites": [], "questions": questions}
