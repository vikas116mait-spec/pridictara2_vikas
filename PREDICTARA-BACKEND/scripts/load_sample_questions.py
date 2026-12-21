"""
Loads the hand-written sample question set (app/data/sample_questions/*.jsonl) into the question bank.
The server also does this itself at startup (LOAD_SAMPLE_QUESTIONS, on by default) for the offered classes.

    python -m scripts.load_sample_questions            # add any that are missing (safe to re-run)
    python -m scripts.load_sample_questions --approve  # also approve them, as the server does at startup
    python -m scripts.load_sample_questions --dry-run  # only report what would happen
    python -m scripts.load_sample_questions --remove   # delete every sample question again

A question whose topic ("c") was changed in the file is moved to the new topic, keeping its id, so students'
past answers still point at it. It is matched by its exact question text.

Without --approve, questions are saved as drafts: they appear in the curriculum editor and are used in tests only
after a teacher approves them (or straight away if AI_QUESTIONS_REQUIRE_REVIEW=false). Uses the database from .env.
"""

import argparse
import sys
from pathlib import Path

from app.core.database import SessionLocal
from app.services.sample_bank import DATA_DIR, ID_PREFIX, load, parse_line, remove  # noqa: F401 (used by other scripts)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=DATA_DIR)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--approve", action="store_true", help="approve the questions (every answer key was checked)")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        if args.remove:
            n = remove(db)
            db.rollback() if args.dry_run else db.commit()
            print(f"{'Would remove' if args.dry_run else 'Removed'} {n} sample question(s).")
            return 0

        result = load(db, args.dir, approve_checked=args.approve)
        db.rollback() if args.dry_run else db.commit()
        problems = result["problems"]
        print(f"{'Would add' if args.dry_run else 'Added'} {result['added']}, moved to a new topic {result['moved']}, "
              f"already present {result['present']}, approved {result['approved']}, problems {len(problems)}.")
        for p in problems[:40]:
            print("  !", p)
        return 1 if problems else 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
