"""Helpers for the Curriculum Intelligence Graph (CIG) stored in curriculum_records."""

import re
from typing import Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import iso
from app.data.seed_data import CONCEPTS_DB
from app.models.db_models import ChapterDB, CurriculumRecordDB


def chapter_order():
    """Chapter sort order: by grade, then the current book before any "(old book)" chapters, then number."""
    return (ChapterDB.class_level, ChapterDB.name.like("%(old book)"), ChapterDB.number)


def level_offered(class_level: Optional[int]) -> bool:
    """Whether a chapter or topic of this class is offered (OFFERED_CLASSES); other classes stay hidden."""
    return (class_level or 6) in settings.offered_classes


def offered_levels(column):
    """SQL condition: the class level in this column is offered (a missing level counts as 6, as above)."""
    cond = column.in_(settings.offered_classes)
    return or_(cond, column.is_(None)) if 6 in settings.offered_classes else cond


def offered_chapters():
    """SQL condition for chapters of the offered classes."""
    return offered_levels(ChapterDB.class_level)


# Edge relations where the source must be learned before the target.
DEPENDENCY_RELATIONS = {"prerequisite_of", "prerequisite_for", "requires", "supports"}

PRIOR_GRADE_PREFIXES = ("G4-", "G5-")
CROSS_SUBJECT_PREFIXES = ("SCI-", "GEO-", "BIO-", "PHY-", "ART-")

_TARGET_SPLIT = re.compile(r"\s*(?:/|,|;|->)\s*")

# The original hand-written fraction set used its own concept ids. The CIG is the single concept database,
# so those ids are mapped onto the CIG concept they describe wherever a question, module or request uses them.
# (Old reports keep the id they were saved with and still display by name.)
SEED_ALIASES: Dict[str, str] = {
    "basic_fractions": "FRC-02",
    "equivalent_fractions": "FRC-09",
    "fraction_addition": "FRC-17",
    "word_problems_fractions": "FRC-20",
}
_ALIAS_SEEDS = {cig: seed for seed, cig in SEED_ALIASES.items()}

# Curriculum (board and textbook) each grade and subject follows.
CURRICULA = [
    {"class_level": 6, "subject": "Mathematics", "board": "NCERT", "curriculum_name": "Ganita Prakash",
     "description": "National Curriculum Framework for Middle Stage (Class 6 Mathematics)", "is_primary": True},
    {"class_level": 7, "subject": "Mathematics", "board": "NCERT", "curriculum_name": "Ganita Prakash (Grade 7)",
     "description": "NCERT Class 7 Mathematics: Ganita Prakash Parts 1 and 2, plus the old book's chapters", "is_primary": False},
    {"class_level": 8, "subject": "Mathematics", "board": "NCERT", "curriculum_name": "Mathematics Grade 8",
     "description": "NCERT Class 8 Mathematics Curriculum Ontology", "is_primary": False},
    {"class_level": 5, "subject": "Mathematics", "board": "NCERT", "curriculum_name": "Math-Magic (Grade 5 Foundations)",
     "description": "Prior-Grade Foundational Anchors for Class 6 Middle School Transition", "is_primary": False},
    {"class_level": 6, "subject": "Science", "board": "NCERT", "curriculum_name": "Curiosity (Science Grade 6)",
     "description": "Interdisciplinary STEM Anchors (Physics, Chemistry, Biology & Earth Sciences)", "is_primary": False},
    {"class_level": 7, "subject": "Science", "board": "NCERT", "curriculum_name": "Curiosity (Science Grade 7)",
     "description": "NCERT Class 7 Science (Physics, Chemistry, Biology & Earth Sciences)", "is_primary": False},
]
DEFAULT_BOARD = "NCERT"


def canonical_id(concept_id: Optional[str]) -> Optional[str]:
    """The CIG id for a concept id (legacy fraction ids map to their CIG concept)."""
    return SEED_ALIASES.get(concept_id, concept_id) if concept_id else concept_id


def seed_alias_of(concept_id: str) -> Optional[str]:
    """The legacy fraction id whose hand-written content belongs to this CIG concept, if any."""
    return _ALIAS_SEEDS.get(concept_id)


def curriculum_for(class_level: Optional[int], subject: Optional[str]) -> dict:
    """Board and textbook for a grade and subject."""
    lvl, subj = class_level or 6, (subject or "Mathematics")
    for c in CURRICULA:
        if c["class_level"] == lvl and c["subject"].lower() == subj.lower():
            return {"board": c["board"], "curriculum_name": c["curriculum_name"],
                    "label": f"{c['board']} · {c['curriculum_name']}"}
    return {"board": DEFAULT_BOARD, "curriculum_name": f"{subj} Grade {lvl}", "label": f"{DEFAULT_BOARD} · {subj} Grade {lvl}"}


def parse_edge(source_or_target: Optional[str]) -> Optional[Tuple[str, str]]:
    """'A -> B' -> ('A', 'B'); anything else -> None."""
    if not source_or_target or source_or_target.count("->") != 1:
        return None
    src, tgt = (p.strip() for p in source_or_target.split("->"))
    return (src, tgt) if src and tgt else None


def parse_targets(source_or_target: Optional[str]) -> Set[str]:
    """'PAT-04/PAT-05' -> {'PAT-04', 'PAT-05'}."""
    if not source_or_target:
        return set()
    return {p for p in _TARGET_SPLIT.split(source_or_target.strip()) if p}


def record_prefix(record_id: str) -> str:
    if "-" in record_id:
        return record_id.split("-")[0]
    if "_" in record_id:
        return record_id.split("_")[0]
    return record_id


def record_to_dict(rec: CurriculumRecordDB) -> dict:
    return {
        "record_type": rec.record_type,
        "id": rec.id,
        "name": rec.name,
        "description": rec.description or "",
        "chapter_id": rec.chapter_id,
        "prefix": rec.prefix,
        "source_or_target": rec.source_or_target or "",
        "relation": rec.relation or "",
        "evidence_or_trigger": rec.evidence_or_trigger or "",
        "intervention_or_followup": rec.intervention_or_followup or "",
        "domain": rec.domain or "",
        "class_level": rec.class_level or 6,
        "subject": rec.subject or "Mathematics",
        "curriculum": curriculum_for(rec.class_level, rec.subject)["label"],
        "status": rec.status or "draft",
        "verified_by": rec.verified_by,
        "verified_at": iso(rec.verified_at),
        "verification_notes": rec.verification_notes or "",
        "updated_at": iso(rec.updated_at),
    }


def chapter_to_dict(ch: ChapterDB) -> dict:
    return {
        "id": ch.id,
        "number": ch.number,
        "name": ch.name,
        "prefix": ch.prefix,
        "domain": ch.domain,
        "pages": ch.pages,
        "class_level": ch.class_level or 6,
        "subject": ch.subject or "Mathematics",
        "curriculum": curriculum_for(ch.class_level, ch.subject)["label"],
    }


def find_chapter(db: Session, chapter_ref: str) -> Optional[ChapterDB]:
    """Find a chapter by id or prefix (case-insensitive)."""
    return (
        db.query(ChapterDB)
        .filter((ChapterDB.id.ilike(chapter_ref)) | (ChapterDB.prefix.ilike(chapter_ref)))
        .first()
    )


def downstream_map(db: Session, concept_ids: Iterable[str]) -> Dict[str, List[str]]:
    """For each concept id, the concepts that depend on it (via CIG dependency edges)."""
    wanted = set(concept_ids)
    result: Dict[str, List[str]] = {cid: [] for cid in wanted}
    if not wanted:
        return result
    edges = db.query(CurriculumRecordDB.source_or_target, CurriculumRecordDB.relation).filter(
        CurriculumRecordDB.record_type == "edge"
    )
    for st, relation in edges:
        parsed = parse_edge(st)
        if parsed and parsed[0] != parsed[1] and parsed[0] in wanted and (relation or "") in DEPENDENCY_RELATIONS:
            result[parsed[0]].append(parsed[1])
    return result


def upstream_map(db: Session, concept_ids: Iterable[str]) -> Dict[str, List[str]]:
    """For each concept id, the concepts it depends on (its prerequisites, via CIG dependency edges)."""
    wanted = set(concept_ids)
    result: Dict[str, List[str]] = {cid: [] for cid in wanted}
    if not wanted:
        return result
    edges = db.query(CurriculumRecordDB.source_or_target, CurriculumRecordDB.relation).filter(
        CurriculumRecordDB.record_type == "edge"
    )
    for st, relation in edges:
        parsed = parse_edge(st)
        if parsed and parsed[0] != parsed[1] and parsed[1] in wanted and (relation or "") in DEPENDENCY_RELATIONS and parsed[0] not in result[parsed[1]]:
            result[parsed[1]].append(parsed[0])
    return result


def chapter_concepts(db: Session, chapter_id: str) -> List[CurriculumRecordDB]:
    """Every concept of a chapter (by chapter id or the chapter's prefix), in id order."""
    ch = db.query(ChapterDB).filter_by(id=chapter_id).first()
    return (
        db.query(CurriculumRecordDB)
        .filter(
            CurriculumRecordDB.record_type == "concept",
            (CurriculumRecordDB.chapter_id == chapter_id) | (CurriculumRecordDB.prefix == (ch.prefix if ch else "__none__")),
        )
        .order_by(CurriculumRecordDB.id)
        .all()
    )


def linked_records_by_type(
    db: Session, concept_ids: Iterable[str], record_types: Iterable[str]
) -> Dict[str, Dict[str, List[CurriculumRecordDB]]]:
    """linked_records for several record types with one query: {record type: {concept id: [records]}}."""
    types = list(dict.fromkeys(record_types))
    wanted = set(concept_ids)
    out: Dict[str, Dict[str, List[CurriculumRecordDB]]] = {t: {cid: [] for cid in wanted} for t in types}
    if not wanted or not types:
        return out
    prefixes = {record_prefix(cid) for cid in wanted}
    rows = db.query(CurriculumRecordDB).filter(CurriculumRecordDB.record_type.in_(types)).order_by(CurriculumRecordDB.id)
    for rec in rows:
        targets = parse_targets(rec.source_or_target)
        if not targets or not ({record_prefix(t) for t in targets} & prefixes):
            continue
        for cid in targets & wanted:
            out[rec.record_type][cid].append(rec)
    return out


def linked_records(db: Session, concept_ids: Iterable[str], record_type: str) -> Dict[str, List[CurriculumRecordDB]]:
    """CIG records of one type (misconception, intervention, mastery_rule, resource) grouped by the concept they name."""
    return linked_records_by_type(db, concept_ids, (record_type,))[record_type]


def concept_metadata(db: Session, concept_ids: Iterable[str]) -> Dict[str, dict]:
    """
    Name, mastery threshold, downstream and prerequisite concepts for seed or CIG concepts, plus the CIG's
    candidate misconceptions and mastery rule for each.
    """
    ids = set(concept_ids)
    meta: Dict[str, dict] = {}
    cig_ids = [cid for cid in ids if cid not in CONCEPTS_DB]
    cig_records = {}
    if cig_ids:
        cig_records = {
            r.id: r
            for r in db.query(CurriculumRecordDB).filter(
                CurriculumRecordDB.id.in_(cig_ids), CurriculumRecordDB.record_type == "concept"
            )
        }
    cig_downstream = downstream_map(db, cig_ids)
    cig_upstream = upstream_map(db, cig_ids)
    linked = linked_records_by_type(db, cig_ids, ("misconception", "mastery_rule"))
    misconceptions, rules = linked["misconception"], linked["mastery_rule"]
    for cid in ids:
        seed = CONCEPTS_DB.get(cid)
        if seed:
            meta[cid] = {
                "name": seed.name,
                "mastery_threshold": seed.mastery_threshold,
                "downstream": list(seed.downstream_impact),
                "upstream": list(seed.prerequisites),
                "misconceptions": [],
                "mastery_rule": None,
            }
        else:
            rec = cig_records.get(cid)
            meta[cid] = {
                "name": rec.name if rec else cid.replace("_", " ").replace("-", " ").title(),
                "mastery_threshold": 0.75,
                "downstream": cig_downstream.get(cid, []),
                "upstream": cig_upstream.get(cid, []),
                "misconceptions": [
                    {"id": m.id, "name": m.name, "evidence": m.evidence_or_trigger or "",
                     "follow_up": m.intervention_or_followup or ""}
                    for m in misconceptions.get(cid, [])
                ],
                "mastery_rule": next((r.description for r in rules.get(cid, []) if r.description), None),
            }
    # Names for the downstream concepts too, so reports say "blocks Proper fractions", not "blocks FRC-04".
    extra = {d for m in meta.values() for d in m["downstream"] + m["upstream"]} - set(meta)
    extra_cig = [d for d in extra if d not in CONCEPTS_DB]
    extra_names = {}
    if extra_cig:
        extra_names = dict(
            db.query(CurriculumRecordDB.id, CurriculumRecordDB.name).filter(CurriculumRecordDB.id.in_(extra_cig))
        )
    for d in extra:
        seed = CONCEPTS_DB.get(d)
        meta[d] = {
            "name": seed.name if seed else extra_names.get(d) or d.replace("_", " ").replace("-", " ").title(),
            "mastery_threshold": seed.mastery_threshold if seed else 0.75,
            "downstream": [],
            "upstream": [],
            "misconceptions": [],
            "mastery_rule": None,
            "reference_only": True,
        }
    return meta


def concept_exists(db: Session, concept_id: str) -> bool:
    if concept_id in CONCEPTS_DB:
        return True
    return (
        db.query(CurriculumRecordDB.id)
        .filter(CurriculumRecordDB.id == concept_id, CurriculumRecordDB.record_type == "concept")
        .first()
        is not None
    )
