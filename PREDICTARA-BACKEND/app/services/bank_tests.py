"""Student-requested tests from verified database questions. No generative fallback."""
import secrets
from collections import Counter
from itertools import product
from typing import Literal, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.db_models import AssessmentSessionDB, ChapterDB, CurriculumRecordDB
from app.models.schemas import Question
from app.services.graph import chapter_order, offered_chapters
from app.services.question_bank import bank_questions
from app.services.sessions import resolve_target

Difficulty = Literal["mixed", "easy", "medium", "hard"]
WEIGHTS = {"easy": 3, "medium": 4, "hard": 3}
LIMIT = 20


def bank_target(db, mode, grade, subject, chapter_id=None, concept_id=None, chapter_ids=None):
    if mode not in ("chapters", "subject"):
        if chapter_ids is not None:
            raise HTTPException(422, "Choose the combined chapters option.")
        return resolve_target(db, mode, grade, subject, chapter_id, concept_id)
    if chapter_id or concept_id or (mode == "subject" and chapter_ids is not None):
        raise HTTPException(422, "Choose only one test scope.")
    catalog = db.query(ChapterDB.id, ChapterDB.name).filter(
        offered_chapters(), ChapterDB.class_level == grade, ChapterDB.subject == subject,
    ).order_by(*chapter_order(), ChapterDB.id).all()
    offered = [cid for cid, _ in catalog]
    if mode == "subject":
        # Different editions cover the same year. Do not mix them into one paper by default.
        offered = [cid for cid, name in catalog if not name.endswith("(old book)")] or offered
    picked = (chapter_ids or "").split(",") if mode == "chapters" else offered
    if not 2 <= len(picked) <= LIMIT or len(set(picked)) != len(picked) or not set(picked) <= set(offered):
        raise HTTPException(422, f"Select 2 to {LIMIT} different chapters from this grade and subject.")
    return {"mode": mode, "grade": grade, "subject": subject, "concept_id": None, "chapter_id": None,
            "chapter_ids": [cid for cid in offered if cid in picked]}


def _pool(db: Session, target: dict) -> tuple[list[Question], int]:
    chapters = target.get("chapter_ids") or ([target["chapter_id"]] if target["chapter_id"] else [])
    if chapters:
        prefixes = db.query(ChapterDB.prefix).filter(ChapterDB.id.in_(chapters))
        ids = [cid for (cid,) in db.query(CurriculumRecordDB.id).filter(
            CurriculumRecordDB.record_type == "concept",
            CurriculumRecordDB.chapter_id.in_(chapters) | CurriculumRecordDB.prefix.in_(prefixes),
        )]
    else:
        ids = [target["concept_id"]]
    pool = []
    seen = set()
    for q in bank_questions(db, ids, verified_only=True):
        if chapters and q.chapter_id not in chapters:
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


def _allocation(target, pool, difficulty):
    """Distribute slots evenly across chapters. Find the closest feasible mix using
    dynamic programming over totals, bounded by the 20-question test size."""
    chapters = target.get("chapter_ids")
    if not chapters:
        return {None: _plan(pool, difficulty)}
    stock = {ch: Counter(q.difficulty for q in pool if q.chapter_id == ch
                         and difficulty in ("mixed", q.difficulty)) for ch in chapters}
    if any(not counts for counts in stock.values()):
        return {}
    slots = dict.fromkeys(chapters, 0)
    for _ in range(LIMIT):
        eligible = [ch for ch in chapters if slots[ch] < sum(stock[ch].values())]
        if not eligible:
            break
        slots[min(eligible, key=slots.get)] += 1

    # Keep a single path per total. Prefer variety within chapters when several paths work.
    paths = {(0, 0, 0): {}}
    for ch, n in slots.items():
        ranges = [range(min(n, stock[ch][level]) + 1) for level in WEIGHTS]
        choices = sorted((v for v in product(*ranges) if sum(v) == n), key=max)
        updated = {}
        for totals, path in paths.items():
            for choice in choices:
                key = tuple(a + b for a, b in zip(totals, choice, strict=True))
                if key not in updated:
                    updated[key] = {**path, ch: dict(zip(WEIGHTS, choice, strict=True))}
        paths = updated
    goal = _plan(pool, difficulty)
    best = min(paths, key=lambda counts: sum((a - b) ** 2 for a, b in zip(counts, goal.values(), strict=True)))
    return paths[best]


def _totals(allocation):
    return {level: sum(plan[level] for plan in allocation.values()) for level in WEIGHTS}


def _minimum(target: dict) -> int:
    return (settings.MIN_REAL_QUESTIONS_PER_TEST if target["mode"] != "concept"
            else settings.MIN_TOPIC_TEST_QUESTIONS)


def bank_options(db: Session, target: dict) -> dict:
    pool, _ = _pool(db, target)
    return {**target, "minimum": _minimum(target), "mix": _totals(_allocation(target, pool, "mixed")),
            "available": {level: _totals(_allocation(target, pool, level))[level] for level in WEIGHTS}}


def make_bank_test(db: Session, target: dict, user_id: str, difficulty: Difficulty,
                   prefer_concept_ids: Optional[list[str]] = None) -> dict:
    pool, total_concepts = _pool(db, target)
    allocation = _allocation(target, pool, difficulty)
    if not allocation:
        raise HTTPException(409, "Every selected chapter needs verified questions at this difficulty.")
    plan = _totals(allocation)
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
    combined = bool(target.get("chapter_ids"))
    taken = Counter()
    questions = []
    for chapter, remaining in allocation.items():
        candidates = [q for q in pool if not combined or q.chapter_id == chapter]
        # The report needs two answers per concept. Prefer pairs, then extend to untouched topics.
        def rank(q: Question) -> tuple:
            count = taken[q.concept_id]
            return (bool(preferred) and q.concept_id not in preferred,
                    0 if count == 1 or (preferred and count == 2) else 1 if not count else 2, count, q.id in used)
        for _ in range(sum(remaining.values())):
            chosen = min((q for q in candidates if remaining[q.difficulty]), key=rank)
            candidates.remove(chosen)
            remaining[chosen.difficulty] -= 1
            taken[chosen.concept_id] += 1
            questions.append(chosen)
    random.shuffle(questions)
    return {**target, "source": "question_bank", "difficulty": difficulty, "difficulty_counts": plan,
            "total_questions": n, "real_questions": n, "new_questions": 0,
            "blueprint": dict(Counter(q.category for q in questions)), "resolved_concepts": list(taken),
            "chapter_concept_count": total_concepts, "resolved_prerequisites": [], "questions": questions}
