"""Student-requested tests from verified database questions. No generative fallback."""
import secrets
from collections import Counter
from itertools import product
from typing import Literal, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.db_models import ChapterDB, CurriculumRecordDB
from app.models.schemas import Question
from app.services.bloom import comprehensive_test, coverage
from app.services.graph import chapter_order, offered_chapters, upstream_map
from app.services.question_bank import bank_questions
from app.services.question_quality import exposures, normalized, pattern, unseen
from app.services.sessions import resolve_target

Difficulty = Literal["mixed", "easy", "medium", "hard", "advanced"]
WEIGHTS = {"easy": 3, "medium": 4, "hard": 2, "advanced": 1}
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
        level = q.difficulty
        text = normalized(q.prompt)
        if not text or text in seen or level not in WEIGHTS:
            continue
        if len(q.options) < 2 or sum(o.is_correct for o in q.options) != 1:
            continue
        seen.add(text)
        pool.append(q)
    return pool, len(ids)


def adaptive_pool(db, target, user_id, preferred, reassessment):
    """Keep real levels and alternative probes available until each adaptive decision."""
    pool, _ = _pool(db, target)
    seen = exposures(db, user_id, target)
    if reassessment:
        pool = [q for q in pool if unseen(q, seen) and (not preferred or q.concept_id in preferred)]
    needed = 3 if reassessment else _minimum(target)
    if len(pool) < needed:
        kind = "unused approved" if reassessment else "approved"
        raise HTTPException(409, f"Only {len(pool)} {kind} questions for these topics. "
                            f"This check needs {needed}. Ask your teacher for more questions.")
    ids = {q.concept_id for q in pool}
    links = upstream_map(db, ids)
    # Only directly linked, same-subject foundations. Never use them to meet minimum coverage.
    external = {cid for values in links.values() for cid in values} - ids
    texts = {normalized(q.prompt) for q in pool}
    if external:
        allowed = [cid for (cid,) in db.query(CurriculumRecordDB.id).filter(
            CurriculumRecordDB.id.in_(external), CurriculumRecordDB.record_type == "concept",
            CurriculumRecordDB.subject == target["subject"], CurriculumRecordDB.class_level <= target["grade"])]
        for q in bank_questions(db, allowed, verified_only=True):
            text = normalized(q.prompt)
            if text not in texts and (not reassessment or unseen(q, seen)):
                pool.append(q)
                texts.add(text)
    secrets.SystemRandom().shuffle(pool)
    return pool, ids, seen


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
    paths = {(0,) * len(WEIGHTS): {}}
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
    return {**target, "comprehensive": coverage(target, pool), "minimum": _minimum(target), "mix": _totals(_allocation(target, pool, "mixed")),
            "available": {level: _totals(_allocation(target, pool, level))[level] for level in WEIGHTS}}


def make_bank_test(db: Session, target: dict, user_id: str, difficulty: Difficulty,
                   prefer_concept_ids: Optional[list[str]] = None, *, reassessment=False, comprehensive=False) -> dict:
    pool, total_concepts = _pool(db, target)
    if comprehensive:
        if reassessment or difficulty != "mixed" or target["mode"] == "concept":
            raise HTTPException(422, "Choose a mixed chapter or subject test for the six skills.")
        return comprehensive_test(target, pool, exposures(db, user_id, target)["ids"], total_concepts)
    if reassessment:
        seen = exposures(db, user_id, target)
        pool = [q for q in pool if unseen(q, seen) and (not prefer_concept_ids or q.concept_id in prefer_concept_ids)]
    allocation = _allocation(target, pool, difficulty)
    if not allocation:
        raise HTTPException(409, "Every selected chapter needs verified questions at this difficulty.")
    plan = _totals(allocation)
    n, required = sum(plan.values()), _minimum(target)
    if n < required:
        advice = "Try Mixed or choose another chapter." if difficulty != "mixed" else "Ask your teacher to approve more questions."
        raise HTTPException(409, f"Only {n} verified questions are available. This test needs {required}. {advice}")

    used = set() if reassessment else exposures(db, user_id, target)["ids"]
    preferred = set(prefer_concept_ids or [])
    random = secrets.SystemRandom()
    random.shuffle(pool)
    combined = bool(target.get("chapter_ids"))
    templates = set()
    levels = Counter()
    taken = Counter()
    questions = []
    for chapter, remaining in allocation.items():
        candidates = [q for q in pool if not combined or q.chapter_id == chapter]
        # The report needs two answers per concept. Prefer pairs, then extend to untouched topics.
        def rank(q: Question) -> tuple:
            count = taken[q.concept_id]
            return (bool(preferred) and q.concept_id not in preferred,
                    0 if count == 1 or (preferred and count == 2) else 1 if not count else 2, count, q.id in used,
                    q.bloom_source != "teacher", levels[q.bloom_level], pattern(q.prompt) in templates)
        for _ in range(sum(remaining.values())):
            chosen = min((q for q in candidates if remaining[q.difficulty]), key=rank)
            candidates.remove(chosen)
            remaining[chosen.difficulty] -= 1
            taken[chosen.concept_id] += 1
            levels[chosen.bloom_level] += 1
            templates.add(pattern(chosen.prompt))
            questions.append(chosen)
    random.shuffle(questions)
    return {**target, "source": "question_bank", "difficulty": difficulty, "difficulty_counts": plan,
            "total_questions": n, "real_questions": n, "new_questions": 0,
            "blueprint": dict(Counter(q.category for q in questions)), "resolved_concepts": list(taken),
            "chapter_concept_count": total_concepts, "resolved_prerequisites": [], "questions": questions}
