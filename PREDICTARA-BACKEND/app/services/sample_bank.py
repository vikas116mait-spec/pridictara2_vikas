"""
The hand-written sample question set (app/data/sample_questions/*.jsonl): reading, checking and loading it into the
question bank. Used at startup (LOAD_SAMPLE_QUESTIONS) and by scripts/load_sample_questions.py.

The original set was independently checked. Supplementary skill items carry a separate source note. With approve
(APPROVE_SAMPLE_QUESTIONS, used at startup) questions are saved as approved, and ones still waiting as drafts are
approved; otherwise they are drafts, used in tests only after a teacher approves them (one click per chapter) or
straight away if AI_QUESTIONS_REQUIRE_REVIEW=false. A question a teacher held back is never approved here.
"""

import hashlib
import json
import random
from pathlib import Path
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models.db_models import CurriculumRecordDB, QuestionDB
from app.models.schemas import ErrorCategory, Question, QuestionOption
from app.services.answer_check import equivalent_options_problem
from app.services.graph import record_prefix
from app.services.question_bank import SPEC_MARK, question_to_db, spec_evidence

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "sample_questions"
ID_PREFIX = "q_smp_"
AUTHOR = "Sample set (AI-written, unreviewed)"
CHECKED_AUTHOR = "Sample set (answer key checked)"
CHECKED_NOTE = ("Sample question written by an AI assistant. Its answer key was confirmed by a separate checker who "
                "solved it without seeing the key, so it was approved automatically (APPROVE_SAMPLE_QUESTIONS).")
SPEC_PREFIX = "AS-SMP-"
MISTAKES = {
    "C": ErrorCategory.CALCULATION_ARITHMETIC, "F": ErrorCategory.FORMULA_CONFUSION,
    "P": ErrorCategory.PREREQUISITE_CONCEPT_GAP, "M": ErrorCategory.MISCONCEPTION_REPRESENTATION,
    "G": ErrorCategory.IMPULSIVE_GUESS,
}
DIFFICULTIES = ("easy", "medium", "hard", "advanced")
CATEGORIES = ("factual_recall", "judgement", "basic_understanding", "concept_application", "conceptual_reasoning", "higher_order_thinking")
SECONDS = {"easy": 75, "medium": 110, "hard": 140, "advanced": 170}


def parse_line(raw: dict) -> dict:
    """Validates one line; raises ValueError with the reason."""
    opts = raw.get("o")
    if not isinstance(opts, list) or len(opts) != 4 or not all(isinstance(o, str) and o.strip() for o in opts):
        raise ValueError("needs exactly 4 non-empty options")
    if len({o.strip().lower() for o in opts}) != 4:
        raise ValueError("duplicate options")
    prompt = str(raw.get("q") or "").strip()
    if len(prompt) < 10:
        raise ValueError("question text too short")
    problem = equivalent_options_problem(prompt, [o.strip() for o in opts])
    if problem:
        raise ValueError(problem)
    if raw.get("d") not in DIFFICULTIES:
        raise ValueError(f"bad difficulty {raw.get('d')!r}")
    if raw.get("u") not in ("t", "p"):
        raise ValueError("u must be 't' or 'p'")
    marks = list(raw.get("m") or []) + ["M"] * 3
    whys = [str(w) for w in (raw.get("w") or [])] + [""] * 3
    return {
        "concept": str(raw.get("c") or "").strip(), "practice": raw["u"] == "p", "difficulty": raw["d"],
        "category": raw.get("k") if raw.get("k") in CATEGORIES else "concept_application", "prompt": prompt,
        "options": [o.strip() for o in opts], "marks": [MISTAKES.get(m, MISTAKES["M"]) for m in marks[:3]],
        "whys": whys[:3], "steps": [str(s).strip() for s in (raw.get("s") or []) if str(s).strip()][:5],
    }


def build(item: dict, concept: CurriculumRecordDB) -> Question:
    digest = hashlib.sha1(f"{item['concept']}|{item['prompt']}".encode()).hexdigest()
    qid = f"{ID_PREFIX}{digest[:12]}"
    code = "".join(ch for ch in concept.id.upper() if ch.isalnum())[:12]
    raw = [(item["options"][0], True, None, "Correct answer.")] + [
        (item["options"][i + 1], False, item["marks"][i], item["whys"][i]) for i in range(3)
    ]
    random.Random(digest).shuffle(raw)  # stable order, so re-running never changes option ids
    options = [
        QuestionOption(
            id=f"{qid}_{letter.lower()}", key=letter, text=text, is_correct=correct, error_category=cat,
            error_code=None if correct else f"ERR_{cat.value[:7]}_{code}", rationale=why or None,
        )
        for letter, (text, correct, cat, why) in zip("ABCD", raw, strict=True)
    ]
    kind = "Practice" if item["practice"] else item["category"].replace("_", " ").title()
    return Question(
        id=qid, concept_id=concept.id, concept_name=concept.name, chapter_id=concept.chapter_id,
        title=f"{concept.name} — {kind} ({item['difficulty']})", prompt=item["prompt"], options=options,
        difficulty=item["difficulty"], category="practice" if item["practice"] else item["category"],
        benchmark_seconds=SECONDS[item["difficulty"]], solution_steps=item["steps"],
    )


def read_items(data_dir: Path):
    for path in sorted(data_dir.glob("*.jsonl")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                yield path.name, n, parse_line(json.loads(line)), None
            except (ValueError, TypeError) as e:
                yield path.name, n, None, str(e)


def spec_id(question_id: str) -> str:
    """The id of the review record that holds a sample question's status."""
    return f"{SPEC_PREFIX}{question_id[len(ID_PREFIX):].upper()}"


def approve(spec: CurriculumRecordDB, now, category=None) -> None:
    spec.status, spec.verified_by, spec.verification_notes = "verified", CHECKED_AUTHOR, CHECKED_NOTE
    if category in ("factual_recall", "judgement"):
        spec.verified_by = "Platform sample"
        spec.verification_notes = "Approved by the sample bank setting. The skill tag still needs teacher review."
    spec.verified_at = spec.updated_at = now


def move(db, row: QuestionDB, q: Question) -> None:
    """Points an already loaded question at its new topic; its id, options and answers stay as they are."""
    row.concept_id, row.concept_name, row.chapter_id, row.title = q.concept_id, q.concept_name, q.chapter_id, q.title
    spec = db.get(CurriculumRecordDB, spec_id(row.id))
    if spec is not None:
        spec.source_or_target, spec.prefix, spec.name = q.concept_id, record_prefix(q.concept_id), q.title


def remove(db) -> int:
    n = db.query(QuestionDB).filter(QuestionDB.id.like(f"{ID_PREFIX}%")).delete(synchronize_session=False)
    db.query(CurriculumRecordDB).filter(
        CurriculumRecordDB.record_type == "assessment",
        CurriculumRecordDB.evidence_or_trigger.like(f"{SPEC_MARK}{ID_PREFIX}%"),
    ).delete(synchronize_session=False)
    return n


def load(db: Session, data_dir: Path = DATA_DIR, levels: Optional[Iterable[int]] = None,
         approve_checked: bool = False) -> dict:
    """
    Adds every sample question that is missing (safe to repeat) and moves any whose topic changed in the file.
    With levels, only questions on topics of those classes. With approve_checked, new questions are saved as
    approved and loaded ones still waiting as drafts are approved. Nothing is committed: the caller commits.
    Returns {"added", "moved", "present", "approved", "problems": [...]}.
    """
    wanted = set(levels) if levels is not None else None
    concepts = {
        c.id: c for c in db.query(CurriculumRecordDB).filter_by(record_type="concept")
        if wanted is None or (c.class_level or 6) in wanted
    }
    loaded = db.query(QuestionDB.id, QuestionDB.prompt, QuestionDB.concept_id).filter(
        QuestionDB.id.like(f"{ID_PREFIX}%")).all()
    have = {qid for qid, _, _ in loaded}
    by_prompt = {prompt.strip(): (qid, cid) for qid, prompt, cid in loaded}
    # Review records still waiting as drafts, fetched in one query; "approved" counts the ones approved now.
    drafts = {
        r.id: r for r in db.query(CurriculumRecordDB).filter(
            CurriculumRecordDB.id.like(f"{SPEC_PREFIX}%"), CurriculumRecordDB.status == "draft")
    } if approve_checked else {}
    added = present = moved = approved = 0
    problems = []
    first_seen = {}
    now = utcnow()
    for fname, n, item, err in read_items(data_dir):
        if err:
            problems.append(f"{fname}:{n}: {err}")
            continue
        # Questions are matched by their text, so a repeated text would move one question between two topics on
        # every load. The later copy is skipped and reported.
        if item["prompt"] in first_seen:
            problems.append(f"{fname}:{n}: same question text as {first_seen[item['prompt']]}")
            continue
        first_seen[item["prompt"]] = f"{fname}:{n}"
        concept = concepts.get(item["concept"])
        if concept is None:
            if wanted is None:
                problems.append(f"{fname}:{n}: concept {item['concept']!r} is not in this database")
            continue
        q = build(item, concept)
        same = by_prompt.get(q.prompt)
        if same is None and q.id in have:
            present += 1  # its text was edited since: the checked answer key may no longer fit, so it stays as it is
            continue
        if same is not None:
            if same[1] != concept.id:
                move(db, db.get(QuestionDB, same[0]), q)
                moved += 1
            else:
                present += 1
            spec = drafts.pop(spec_id(same[0]), None)
            if spec is not None:
                approve(spec, now, q.category)
                approved += 1
            continue
        have.add(q.id)
        bank_row = question_to_db(q)
        bank_row.school_id = concept.school_id
        db.add(bank_row)
        spec = CurriculumRecordDB(
            school_id=concept.school_id, id=spec_id(q.id), record_type="assessment",
            prefix=record_prefix(concept.id), name=q.title, source_or_target=concept.id, relation="assesses",
            description=q.prompt, evidence_or_trigger=spec_evidence(q.id, [o.text for o in q.options]),
            intervention_or_followup="Sample question; distractors are tagged with the mistake they represent.",
            status="draft", verified_by=AUTHOR, verified_at=now,
            verification_notes="Sample question written by an AI assistant. Not checked by a teacher yet.",
        )
        if approve_checked:
            approve(spec, now, q.category)
        db.add(spec)
        added += 1
    return {"added": added, "moved": moved, "present": present, "approved": approved, "problems": problems}
