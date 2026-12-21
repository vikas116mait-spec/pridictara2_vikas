"""
Loads the hand-written sample question set (app/data/sample_questions/*.jsonl) into the question bank.

    python -m scripts.load_sample_questions            # add any that are missing (safe to re-run)
    python -m scripts.load_sample_questions --dry-run  # only report what would happen
    python -m scripts.load_sample_questions --remove   # delete every sample question again

A question whose topic ("c") was changed in the file is moved to the new topic, keeping its id, so students'
past answers still point at it. It is matched by its exact question text.

Questions are saved as drafts: they appear in the curriculum editor and are used in tests only after a teacher
approves them (or straight away if AI_QUESTIONS_REQUIRE_REVIEW=false). Uses the database from .env.
"""

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

from app.core.database import SessionLocal, utcnow
from app.models.db_models import CurriculumRecordDB, QuestionDB
from app.models.schemas import ErrorCategory, Question, QuestionOption
from app.services.answer_check import equivalent_options_problem
from app.services.graph import record_prefix
from app.services.question_bank import SPEC_MARK, question_to_db, spec_evidence

DATA_DIR = Path(__file__).resolve().parent.parent / "app" / "data" / "sample_questions"
ID_PREFIX = "q_smp_"
AUTHOR = "Sample set (AI-written, unreviewed)"
MISTAKES = {
    "C": ErrorCategory.CALCULATION_ARITHMETIC, "F": ErrorCategory.FORMULA_CONFUSION,
    "P": ErrorCategory.PREREQUISITE_CONCEPT_GAP, "M": ErrorCategory.MISCONCEPTION_REPRESENTATION,
    "G": ErrorCategory.IMPULSIVE_GUESS,
}
DIFFICULTIES = ("easy", "medium", "hard", "advanced")
CATEGORIES = ("basic_understanding", "concept_application", "conceptual_reasoning", "higher_order_thinking")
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


def move(db, row: QuestionDB, q: Question) -> None:
    """Points an already loaded question at its new topic; its id, options and answers stay as they are."""
    row.concept_id, row.concept_name, row.chapter_id, row.title = q.concept_id, q.concept_name, q.chapter_id, q.title
    spec = db.get(CurriculumRecordDB, f"AS-SMP-{row.id[len(ID_PREFIX):].upper()}")
    if spec is not None:
        spec.source_or_target, spec.prefix, spec.name = q.concept_id, record_prefix(q.concept_id), q.title


def remove(db) -> int:
    n = db.query(QuestionDB).filter(QuestionDB.id.like(f"{ID_PREFIX}%")).delete(synchronize_session=False)
    db.query(CurriculumRecordDB).filter(
        CurriculumRecordDB.record_type == "assessment",
        CurriculumRecordDB.evidence_or_trigger.like(f"{SPEC_MARK}{ID_PREFIX}%"),
    ).delete(synchronize_session=False)
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=DATA_DIR)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--remove", action="store_true")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        if args.remove:
            n = remove(db)
            db.rollback() if args.dry_run else db.commit()
            print(f"{'Would remove' if args.dry_run else 'Removed'} {n} sample question(s).")
            return 0

        concepts = {c.id: c for c in db.query(CurriculumRecordDB).filter_by(record_type="concept").all()}
        loaded = db.query(QuestionDB).filter(QuestionDB.id.like(f"{ID_PREFIX}%")).all()
        have = {q.id for q in loaded}
        by_prompt = {q.prompt.strip(): q for q in loaded}
        added = skipped = moved = 0
        problems = []
        now = utcnow()
        for fname, n, item, err in read_items(args.dir):
            if err:
                problems.append(f"{fname}:{n}: {err}")
                continue
            concept = concepts.get(item["concept"])
            if concept is None:
                problems.append(f"{fname}:{n}: concept {item['concept']!r} is not in this database")
                continue
            q = build(item, concept)
            same = by_prompt.get(q.prompt)
            if same is not None:
                if same.concept_id != concept.id:
                    move(db, same, q)
                    moved += 1
                else:
                    skipped += 1
                continue
            if q.id in have:
                skipped += 1
                continue
            have.add(q.id)
            db.add(question_to_db(q))
            db.add(CurriculumRecordDB(
                id=f"AS-SMP-{q.id[len(ID_PREFIX):].upper()}", record_type="assessment",
                prefix=record_prefix(concept.id), name=q.title, source_or_target=concept.id, relation="assesses",
                description=q.prompt, evidence_or_trigger=spec_evidence(q.id, [o.text for o in q.options]),
                intervention_or_followup="Sample question; distractors are tagged with the mistake they represent.",
                status="draft", verified_by=AUTHOR, verified_at=now,
                verification_notes="Sample question written by an AI assistant. Not checked by a teacher yet.",
            ))
            added += 1
        db.rollback() if args.dry_run else db.commit()
        print(f"{'Would add' if args.dry_run else 'Added'} {added}, moved to a new topic {moved}, "
              f"already present {skipped}, problems {len(problems)}.")
        for p in problems[:40]:
            print("  !", p)
        return 1 if problems else 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
