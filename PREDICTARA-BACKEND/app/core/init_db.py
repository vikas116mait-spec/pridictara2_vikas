"""
Idempotent seeding of reference data (curriculum graph, seed concepts and questions)
and, when SEED_DEMO_DATA is enabled, demo accounts.

Run manually with:  python -m app.core.init_db
Schema changes are handled by Alembic (see app/core/migrate.py), not here.
"""

import json
import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.data.additional_chapters import ADDITIONAL_CHAPTERS
from app.data.graph_fixes import EDGE_FIXES, edge_id
from app.data.seed_data import CONCEPTS_DB, QUESTIONS_DB
from app.models.db_models import (
    ChapterDB,
    ConceptDB,
    CurriculumRecordDB,
    ParentStudentLinkDB,
    QuestionDB,
    SchoolDB,
    UserDB,
)
from app.services import sample_bank
from app.services.graph import record_prefix
from app.services.question_bank import question_to_db

logger = logging.getLogger("predictara.seed")

KG_PATH = Path(__file__).resolve().parent.parent / "data" / "class6_knowledge_graph.json"
CURRICULUM_DIR = Path(__file__).resolve().parent.parent / "data" / "curriculum"
STARTER_AUTHOR = "NCERT Curriculum Framework"
RECORD_FIELDS = ("name", "description", "source_or_target", "relation", "evidence_or_trigger",
                 "intervention_or_followup", "domain", "status", "verified_by", "verification_notes")

DEMO_SCHOOL = {"id": "sch_demo_01", "name": "Predictara Model School", "code": "DEMO_SCH_01"}
DEMO_USERS = [
    {"id": "usr_student_01", "email": "alex.johnson@predictara.edu", "full_name": "Alex Johnson", "role": "STUDENT", "grade_level": 6, "section": "A"},
    {"id": "usr_teacher_01", "email": "sarah.davis@predictara.edu", "full_name": "Sarah Davis", "role": "TEACHER", "grade_level": 6, "section": "Math Dept"},
    {"id": "usr_admin_01", "email": "admin@predictara.edu", "full_name": "Dr. Robert Vance (Principal)", "role": "ADMIN", "grade_level": 6, "section": "Administration"},
    {"id": "usr_parent_01", "email": "parent@predictara.edu", "full_name": "Elena Johnson", "role": "PARENT", "grade_level": 6, "section": "A"},
    {"id": "usr_student_02", "email": "rohan.sharma@predictara.edu", "full_name": "Rohan Sharma", "role": "STUDENT", "grade_level": 6, "section": "B"},
    {"id": "usr_student_03", "email": "priya.patel@predictara.edu", "full_name": "Priya Patel", "role": "STUDENT", "grade_level": 6, "section": "A"},
]
DEMO_PARENT_LINKS = [("usr_parent_01", "usr_student_01")]


def _seed_school(db: Session) -> SchoolDB:
    school = db.query(SchoolDB).filter_by(code=DEMO_SCHOOL["code"]).first()
    if not school:
        school = SchoolDB(
            **DEMO_SCHOOL,
            moderator_enabled_default=settings.DEFAULT_MODERATOR_ENABLED,
            moderator_sla_days=settings.MODERATOR_SLA_DAYS,
        )
        db.add(school)
        db.flush()
    return school


def _seed_demo_users(db: Session, school: SchoolDB) -> None:
    existing = {u.email: u for u in db.query(UserDB).filter(UserDB.email.in_([du["email"] for du in DEMO_USERS]))}
    for du in DEMO_USERS:
        user = existing.get(du["email"])
        if not user:
            db.add(UserDB(**du, school_id=school.id, password_hash=hash_password(settings.DEMO_USER_PASSWORD)))
        elif not user.password_hash or not user.password_hash.startswith("$2"):
            # Upgrade demo accounts created before passwords were enforced.
            user.password_hash = hash_password(settings.DEMO_USER_PASSWORD)
    db.flush()
    linked = set(
        db.query(ParentStudentLinkDB.parent_id, ParentStudentLinkDB.student_id)
        .filter(ParentStudentLinkDB.parent_id.in_([p for p, _ in DEMO_PARENT_LINKS]))
        .all()
    )
    for parent_id, student_id in DEMO_PARENT_LINKS:
        if (parent_id, student_id) not in linked:
            db.add(ParentStudentLinkDB(parent_id=parent_id, student_id=student_id))


def _seed_concepts_and_questions(db: Session) -> None:
    existing = {cid for (cid,) in db.query(ConceptDB.id)}
    for cid, c in CONCEPTS_DB.items():
        if cid not in existing:
            db.add(ConceptDB(**c.model_dump()))
    existing_q = {qid for (qid,) in db.query(QuestionDB.id)}
    for qid, q in QUESTIONS_DB.items():
        if qid not in existing_q:
            db.add(question_to_db(q))


def _seed_curriculum(db: Session) -> None:
    kg = json.loads(KG_PATH.read_text(encoding="utf-8")) if KG_PATH.exists() else {"chapters": [], "records_by_type": {}}

    existing_chapters = {cid for (cid,) in db.query(ChapterDB.id)}
    chapters = [
        {**ch, "pages": ch.get("pages", 20), "class_level": ch.get("class_level", 6), "subject": ch.get("subject", "Mathematics")}
        for ch in kg.get("chapters", [])
    ] + ADDITIONAL_CHAPTERS
    for ch in chapters:
        if ch["id"] not in existing_chapters:
            db.add(ChapterDB(**{k: ch[k] for k in ("id", "number", "name", "prefix", "domain", "pages", "class_level", "subject")}))
            existing_chapters.add(ch["id"])
    chapter_by_prefix = {ch["prefix"]: ch["id"] for ch in chapters}

    existing_records = {rid for (rid,) in db.query(CurriculumRecordDB.id)}
    for r_type, items in kg.get("records_by_type", {}).items():
        for item in items:
            rid = item.get("id")
            if not rid or rid in existing_records:
                continue
            prefix = item.get("prefix") or record_prefix(rid)
            db.add(
                CurriculumRecordDB(
                    id=rid,
                    record_type=r_type,
                    prefix=prefix,
                    chapter_id=item.get("chapter_id") or (chapter_by_prefix.get(prefix) if r_type == "concept" else None),
                    name=item.get("name") or rid,
                    description=item.get("description"),
                    source_or_target=item.get("source_or_target"),
                    relation=item.get("relation"),
                    evidence_or_trigger=item.get("evidence_or_trigger"),
                    intervention_or_followup=item.get("intervention_or_followup"),
                    domain=item.get("domain"),
                    class_level=item.get("class_level", 6),
                    subject=item.get("subject", "Mathematics"),
                    status=item.get("status", "draft"),
                    verified_by=item.get("verified_by"),
                    verification_notes=item.get("verification_notes"),
                )
            )
            existing_records.add(rid)

    # A starter concept for each additional chapter that has no concepts in the graph yet.
    for ach in ADDITIONAL_CHAPTERS:
        cid = f"{ach['prefix']}-01"
        if cid not in existing_records:
            db.add(
                CurriculumRecordDB(
                    id=cid,
                    record_type="concept",
                    chapter_id=ach["id"],
                    prefix=ach["prefix"],
                    name=f"Introduction to {ach['name']}",
                    description=(
                        f"Core conceptual foundations and NCERT competency definitions for {ach['name']} "
                        f"(Class {ach['class_level']} {ach['subject']})."
                    ),
                    domain=ach["domain"],
                    class_level=ach["class_level"],
                    subject=ach["subject"],
                    status="verified",
                    verified_by="NCERT Curriculum Framework",
                )
            )
            existing_records.add(cid)

    _seed_curriculum_files(db, existing_chapters, existing_records)
    _rename_old_book_chapters(db)
    _repair_graph_links(db)


def load_curriculum_files(directory: Path = CURRICULUM_DIR) -> list:
    """Every app/data/curriculum/*.json book: {"chapters": [...], "records": [...]}, sorted by file name."""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))]


def _is_untouched_starter(rec: CurriculumRecordDB) -> bool:
    """The placeholder "Introduction to <chapter>" concept made by the seed and never edited by a teacher."""
    return rec.verified_by == STARTER_AUTHOR and (rec.name or "").startswith("Introduction to ")


def _seed_curriculum_files(db: Session, existing_chapters: set, existing_records: set) -> None:
    """
    Topics, prerequisite links, common mistakes, help ideas and mastery rules for the chapters in
    app/data/curriculum/. Only adds what is missing, except that it replaces a chapter's placeholder
    "Introduction to ..." topic with the real first topic of the same id.
    """
    books = load_curriculum_files()
    chapters = {ch["prefix"]: ch for ch in ADDITIONAL_CHAPTERS}
    for book in books:
        for ch in book.get("chapters", []):
            chapters[ch["prefix"]] = ch
            if ch["id"] not in existing_chapters:
                db.add(ChapterDB(**{k: ch[k] for k in ("id", "number", "name", "prefix", "domain", "pages",
                                                       "class_level", "subject")}))
                existing_chapters.add(ch["id"])
    db.flush()
    # The placeholders the files may replace, fetched in one query. Looking each existing record up on its own
    # cost one database round trip per record (about 1,500) on every start, which is minutes when the database
    # is far from the server.
    starters = {
        rec.id: rec
        for rec in db.query(CurriculumRecordDB).filter(CurriculumRecordDB.verified_by == STARTER_AUTHOR)
        if _is_untouched_starter(rec)
    }
    for book in books:
        for item in book.get("records", []):
            rid = item["id"]
            r_type = item["record_type"]
            prefix = record_prefix(item.get("source_or_target", "").split("->")[-1].split("/")[0].strip()) \
                if r_type != "concept" else record_prefix(rid)
            ch = chapters.get(prefix, {})
            values = {k: item.get(k) for k in RECORD_FIELDS if item.get(k) is not None}
            values.setdefault("status", "draft")
            values.setdefault("verified_by", "Predictara content team (AI-written, unreviewed)")
            if rid in existing_records:
                rec = starters.pop(rid, None)
                if rec is not None and r_type == "concept":
                    for k, v in values.items():
                        setattr(rec, k, v)
                continue
            db.add(CurriculumRecordDB(
                id=rid, record_type=r_type, prefix=prefix,
                chapter_id=ch.get("id") if r_type == "concept" else None,
                class_level=ch.get("class_level", 7), subject=ch.get("subject", "Mathematics"), **values,
            ))
            existing_records.add(rid)


def _repair_graph_links(db: Session) -> None:
    """
    Replaces Class 6 cross-chapter links that named the wrong topics (see app/data/graph_fixes.py) in databases
    seeded before the fix. A link a teacher has edited since (its source or target changed) is left alone.
    """
    db.flush()
    ids = [edge_id(link) for old, new, _ in EDGE_FIXES for link in (old, new)]
    rows = {r.id: r for r in db.query(CurriculumRecordDB).filter(CurriculumRecordDB.id.in_(ids))}
    for old, new, relation in EDGE_FIXES:
        row = rows.get(edge_id(old))
        if row is None or row.record_type != "edge" or (row.source_or_target or "").strip() != old:
            continue
        if edge_id(new) not in rows:
            rows[edge_id(new)] = CurriculumRecordDB(
                id=edge_id(new), record_type="edge", chapter_id=row.chapter_id, prefix=row.prefix, name=row.name,
                description=row.description, source_or_target=new, relation=relation or row.relation,
                evidence_or_trigger=row.evidence_or_trigger, intervention_or_followup=row.intervention_or_followup,
                domain=row.domain, class_level=row.class_level, subject=row.subject, status=row.status,
                verified_by=row.verified_by, verification_notes="Link corrected to the topics its name describes.",
            )
            db.add(rows[edge_id(new)])
        db.delete(row)
        logger.info("Corrected graph link %s to %s", old, new)


def _rename_old_book_chapters(db: Session) -> None:
    """Adds " (old book)" to the old Class 7 Mathematics chapters, unless a teacher renamed them."""
    renamed = [ch for ch in ADDITIONAL_CHAPTERS if ch.get("old_name")]
    rows = {r.id: r for r in db.query(ChapterDB).filter(ChapterDB.id.in_([ch["id"] for ch in renamed]))}
    for ch in renamed:
        row = rows.get(ch["id"])
        if row is not None and row.name == ch["old_name"]:
            row.name = ch["name"]


def _seed_sample_questions(db: Session) -> None:
    """Adds the offered classes' sample questions the question bank does not have yet (APPROVE_SAMPLE_QUESTIONS:
    approved, and waiting drafts approved too)."""
    db.flush()
    result = sample_bank.load(db, levels=settings.offered_classes, approve_checked=settings.APPROVE_SAMPLE_QUESTIONS)
    if result["added"] or result["moved"] or result["approved"]:
        logger.info("Sample questions: added %d, moved %d, approved %d",
                    result["added"], result["moved"], result["approved"])
    for problem in result["problems"][:20]:
        logger.warning("Sample question skipped: %s", problem)


def reserve_owner(db):
    """Reserve a new account only. Never promote an existing user on an email match."""
    if len(settings.SUPER_ADMIN_SETUP_CODE) < 32:
        return
    email = settings.SUPER_ADMIN_EMAIL.strip().lower()
    existing = db.query(UserDB).filter_by(email=email).first()
    if existing:
        if existing.role != "SUPER_ADMIN":
            logger.warning("Owner reservation blocked by an existing account. No role was changed.")
        return
    if db.query(UserDB.id).filter_by(role="SUPER_ADMIN").first():
        return
    db.add(UserDB(email=email, full_name="Predictara owner", role="SUPER_ADMIN", active=False))
    db.flush()
    logger.info("Platform owner reserved. Awaiting one-time setup.")


def seed_database() -> None:
    db = SessionLocal()
    try:
        reserve_owner(db)
        school = _seed_school(db)
        if settings.SEED_DEMO_DATA:
            _seed_demo_users(db, school)
        _seed_concepts_and_questions(db)
        _seed_curriculum(db)
        if settings.LOAD_SAMPLE_QUESTIONS:
            _seed_sample_questions(db)
        db.commit()
        logger.info("Seed data is up to date")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    seed_database()
