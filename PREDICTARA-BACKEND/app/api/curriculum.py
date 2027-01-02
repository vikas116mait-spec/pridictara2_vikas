import uuid
from collections import defaultdict
from typing import Dict, List, Optional, Set

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_editor
from app.core.config import settings
from app.core.database import get_db, utcnow
from app.models.db_models import AssessmentAttemptDB, ChapterDB, CurriculumRecordDB, QuestionDB, UserDB
from app.models.schemas import (
    AIConceptsRequest,
    AIQuestionsRequest,
    BloomSuggestionRequest,
    ChapterCreateRequest,
    ChapterUpdateRequest,
    ConceptCreateRequest,
    CustomQuestionCreateRequest,
    EdgeCreateRequest,
    Question,
    QuestionStatusRequest,
    RecordUpdateRequest,
    RecordVerifyRequest,
    ResourceCreateRequest,
)
from app.services import ai_content, skill_proposals
from app.services.answer_check import validation_issue
from app.services.gemini_service import gemini_service
from app.services.graph import (
    CROSS_SUBJECT_PREFIXES,
    CURRICULA,
    DEPENDENCY_RELATIONS,
    PRIOR_GRADE_PREFIXES,
    chapter_order,
    chapter_to_dict,
    concept_exists,
    find_chapter,
    level_offered,
    offered_chapters,
    offered_levels,
    parse_edge,
    parse_targets,
    record_prefix,
    record_to_dict,
)
from app.services.question_bank import (
    PRACTICE_CATEGORY,
    question_from_db,
    question_specs,
    question_to_db,
    spec_evidence,
    usable_status,
)
from app.services.question_quality import annotate_bank, ensure_alignment

router = APIRouter(tags=["curriculum"])

RECORD_TYPES = ("concept", "edge", "misconception", "assessment", "intervention", "mastery_rule", "resource")
RESOURCE_KINDS = ("video", "activity")



def _author(payload_author: Optional[str], user: UserDB) -> str:
    return user.full_name or "Teacher SME"


def _record_chapter_prefixes(rec: CurriculumRecordDB) -> Set[str]:
    """Chapter prefixes a record belongs to (concepts by id; other records by the concepts they reference)."""
    if rec.record_type == "concept":
        return {rec.prefix or record_prefix(rec.id)}
    if rec.record_type == "edge":
        parsed = parse_edge(rec.source_or_target)
        return {record_prefix(parsed[0]), record_prefix(parsed[1])} if parsed else set()
    return {record_prefix(t) for t in parse_targets(rec.source_or_target)}


# -------------------------------------------------------------
# Read endpoints (any authenticated user)
# -------------------------------------------------------------
@router.get("/curriculum/classes-and-subjects")
def get_classes_and_subjects(_: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(ChapterDB.class_level, ChapterDB.subject, func.count(ChapterDB.id))
        .filter(offered_chapters())
        .group_by(ChapterDB.class_level, ChapterDB.subject)
        .all()
    )
    classes: Dict[int, Set[str]] = defaultdict(set)
    counts: Dict[tuple, int] = {}
    for lvl, subj, n in rows:
        lvl, subj = lvl or 6, subj or "Mathematics"
        classes[lvl].add(subj)
        counts[(lvl, subj)] = n

    default = 6 if 6 in classes else min(classes, default=6)
    return {
        "classes": [
            {"class_level": lvl, "label": f"Grade {lvl}", "subjects": sorted(classes[lvl])} for lvl in sorted(classes)
        ],
        "curricula": [
            {**c, "chapters_count": counts.get((c["class_level"], c["subject"]), 0)}
            for c in CURRICULA if level_offered(c["class_level"])
        ],
        "default": {"class_level": default, "subject": "Mathematics"},
    }


@router.get("/knowledge-graph/chapters")
def get_knowledge_graph_chapters(
    class_level: Optional[int] = None,
    subject: Optional[str] = None,
    _: UserDB = Depends(require_editor),
    db: Session = Depends(get_db),
):
    query = db.query(ChapterDB).filter(offered_chapters())
    if class_level is not None:
        query = query.filter(ChapterDB.class_level == class_level)
    if subject and subject != "ALL":
        query = query.filter(ChapterDB.subject.ilike(subject))
    chapters = query.order_by(*chapter_order()).all()

    concept_counts = dict(
        db.query(CurriculumRecordDB.prefix, func.count(CurriculumRecordDB.id))
        .filter(CurriculumRecordDB.record_type == "concept")
        .group_by(CurriculumRecordDB.prefix)
        .all()
    )
    question_counts: Dict[str, int] = defaultdict(int)
    for cid, n in db.query(QuestionDB.concept_id, func.count(QuestionDB.id)).group_by(QuestionDB.concept_id):
        question_counts[record_prefix(cid)] += n
    return {
        "total_chapters": len(chapters),
        "class_level": class_level,
        "subject": subject,
        "chapters": [{**chapter_to_dict(ch), "concept_count": concept_counts.get(ch.prefix, 0),
                      "question_count": question_counts.get(ch.prefix, 0)} for ch in chapters],
    }


@router.get("/knowledge-graph/chapter/{chapter_id}")
def get_chapter_knowledge_graph(chapter_id: str, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    """A chapter's concepts, edges, misconceptions, assessments and interventions."""
    ch = find_chapter(db, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail=f"Chapter {chapter_id} not found")
    prefix = ch.prefix

    concepts = (
        db.query(CurriculumRecordDB)
        .filter(CurriculumRecordDB.record_type == "concept", CurriculumRecordDB.prefix == prefix)
        .all()
    )
    concept_ids = {c.id for c in concepts}

    others = db.query(CurriculumRecordDB).filter(CurriculumRecordDB.record_type != "concept").all()
    grouped: Dict[str, List[dict]] = defaultdict(list)
    for rec in others:
        if rec.record_type == "edge":
            parsed = parse_edge(rec.source_or_target)
            if parsed and (parsed[0] in concept_ids or parsed[1] in concept_ids):
                grouped["edge"].append(record_to_dict(rec))
        elif parse_targets(rec.source_or_target) & concept_ids:
            grouped[rec.record_type].append(record_to_dict(rec))

    return {
        "chapter_id": ch.id,
        "prefix": prefix,
        "concepts_count": len(concepts),
        "concepts": [record_to_dict(c) for c in concepts],
        "edges_count": len(grouped["edge"]),
        "edges": grouped["edge"],
        "misconceptions": grouped["misconception"],
        "assessments": grouped["assessment"],
        "interventions": grouped["intervention"],
        "mastery_rules": grouped["mastery_rule"],
        "resources": grouped["resource"],
    }


@router.get("/knowledge-graph/cross-network")
def get_cross_network_knowledge_graph(_: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    """Cross-chapter bridges, prior-grade roots and cross-subject (STEM) anchors."""
    all_concepts = db.query(CurriculumRecordDB).filter_by(record_type="concept").all()
    all_edges = db.query(CurriculumRecordDB).filter_by(record_type="edge").all()

    prior = [c for c in all_concepts if c.id.startswith(PRIOR_GRADE_PREFIXES)]
    cross_subject = [c for c in all_concepts if c.id.startswith(CROSS_SUBJECT_PREFIXES)]

    buckets: Dict[str, List[dict]] = defaultdict(list)
    for e in all_edges:
        parsed = parse_edge(e.source_or_target)
        if not parsed:
            continue
        s, t = parsed
        if s.startswith(PRIOR_GRADE_PREFIXES):
            buckets["cross_class"].append(record_to_dict(e))
        elif s.startswith(CROSS_SUBJECT_PREFIXES):
            buckets["cross_subject"].append(record_to_dict(e))
        elif record_prefix(s) != record_prefix(t):
            buckets["cross_chapter"].append(record_to_dict(e))
        else:
            buckets["intra_chapter"].append(e.id)

    return {
        "summary": {
            "total_concepts": len(all_concepts),
            "class_6_concepts": len(all_concepts) - len(prior) - len(cross_subject),
            "prior_grade_concepts": len(prior),
            "cross_subject_concepts": len(cross_subject),
            "total_edges": len(all_edges),
            "intra_chapter_edges": len(buckets["intra_chapter"]),
            "cross_chapter_edges": len(buckets["cross_chapter"]),
            "cross_class_edges": len(buckets["cross_class"]),
            "cross_subject_edges": len(buckets["cross_subject"]),
        },
        "prior_grade_concepts": [record_to_dict(c) for c in prior],
        "cross_subject_concepts": [record_to_dict(c) for c in cross_subject],
        "cross_chapter_edges": buckets["cross_chapter"],
        "cross_class_edges": buckets["cross_class"],
        "cross_subject_edges": buckets["cross_subject"],
    }


def _full_graph(db: Session) -> dict:
    chapters = db.query(ChapterDB).order_by(*chapter_order()).all()
    by_type: Dict[str, List[dict]] = {t: [] for t in RECORD_TYPES}
    for r in db.query(CurriculumRecordDB).order_by(CurriculumRecordDB.id).all():
        by_type.setdefault(r.record_type, []).append(record_to_dict(r))
    return {
        "title": "Predictara Concept Intelligence Graph",
        "chapters": [chapter_to_dict(c) for c in chapters],
        "records_by_type": by_type,
    }


@router.get("/knowledge-graph/full")
def get_full_knowledge_graph(_: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    return _full_graph(db)


@router.get("/knowledge-graph/export")
def export_knowledge_graph(_: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    """Complete, lossless export (all chapter and record fields) for backup or re-seeding."""
    return _full_graph(db)


@router.get("/knowledge-graph/verification-stats")
def get_verification_stats(
    class_level: Optional[int] = None,
    subject: Optional[str] = None,
    _: UserDB = Depends(require_editor),
    db: Session = Depends(get_db),
):
    rec_query = db.query(CurriculumRecordDB).filter(offered_levels(CurriculumRecordDB.class_level))
    if class_level is not None:
        rec_query = rec_query.filter(CurriculumRecordDB.class_level == class_level)
    if subject and subject != "ALL":
        rec_query = rec_query.filter(CurriculumRecordDB.subject.ilike(subject))
    items = rec_query.all()

    def tally(records):
        total = len(records)
        verified = sum(1 for r in records if r.status == "verified")
        revision = sum(1 for r in records if r.status == "needs_revision")
        return total, verified, revision, total - verified - revision

    by_prefix: Dict[str, List[CurriculumRecordDB]] = defaultdict(list)
    for r in items:
        for p in _record_chapter_prefixes(r):
            by_prefix[p].append(r)

    ch_query = db.query(ChapterDB).filter(offered_chapters())
    if class_level is not None:
        ch_query = ch_query.filter(ChapterDB.class_level == class_level)
    if subject and subject != "ALL":
        ch_query = ch_query.filter(ChapterDB.subject.ilike(subject))

    chapters_stats = []
    for ch in ch_query.order_by(*chapter_order()).all():
        t, v, rv, p = tally(by_prefix.get(ch.prefix, []))
        chapters_stats.append({
            "chapter_id": ch.id, "chapter_name": ch.name, "prefix": ch.prefix,
            "total": t, "verified": v, "needs_revision": rv, "pending": p,
            "completion_pct": round(v / t * 100, 1) if t else 0,
        })

    total, verified, revision, pending = tally(items)
    return {
        "class_level": class_level,
        "subject": subject,
        "total_records": total,
        "verified": verified,
        "needs_revision": revision,
        "pending": pending,
        "completion_pct": round(verified / total * 100, 1) if total else 0,
        "chapters": chapters_stats,
    }


# -------------------------------------------------------------
# Write endpoints (TEACHER / ADMIN)
# -------------------------------------------------------------
@router.post("/curriculum/chapter/create", status_code=201)
def create_chapter(payload: ChapterCreateRequest, user: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    prefix = payload.prefix.strip().upper()
    ch_id = payload.id or f"CH{payload.number:02d}_{prefix}"
    if db.query(ChapterDB).filter_by(id=ch_id).first():
        raise HTTPException(status_code=409, detail=f"Chapter {ch_id} already exists.")
    if db.query(ChapterDB).filter_by(prefix=prefix).first():
        raise HTTPException(status_code=409, detail=f"Chapter prefix {prefix} is already in use.")

    ch = ChapterDB(
        id=ch_id, number=payload.number, name=payload.name.strip(), prefix=prefix, domain=payload.domain,
        pages=payload.pages or 20, class_level=payload.class_level, subject=payload.subject,
    )
    db.add(ch)
    starter_id = f"{prefix}-01"
    if not db.query(CurriculumRecordDB).filter_by(id=starter_id).first():
        db.add(CurriculumRecordDB(
            id=starter_id, record_type="concept", chapter_id=ch.id, prefix=prefix,
            name=f"Introduction to {ch.name}",
            description=f"Core competency definitions for {ch.name} (Class {ch.class_level} {ch.subject}).",
            domain=ch.domain, class_level=ch.class_level, subject=ch.subject,
            status="verified", verified_by=_author(None, user), verified_at=utcnow(),
        ))
    db.commit()
    return {"message": f"Chapter {ch.id} created.", "chapter": chapter_to_dict(ch)}


@router.put("/knowledge-graph/record/{record_id}")
def update_knowledge_graph_record(
    record_id: str, payload: RecordUpdateRequest, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)
):
    rec = db.query(CurriculumRecordDB).filter_by(id=record_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found")
    if rec.record_type == "assessment":
        raise HTTPException(409, "Edit assessment items from the question bank.")
    if payload.source_or_target is not None and rec.record_type == "edge" and not parse_edge(payload.source_or_target):
        raise HTTPException(status_code=422, detail="Edge source_or_target must look like 'SOURCE -> TARGET'")
    for fld, value in payload.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(rec, fld, value)
    rec.updated_at = utcnow()
    db.commit()
    return {"message": "Record updated", "record": record_to_dict(rec), "record_type": rec.record_type}


@router.post("/knowledge-graph/verify/{record_id}")
def verify_knowledge_graph_record(
    record_id: str, payload: RecordVerifyRequest, user: UserDB = Depends(require_editor), db: Session = Depends(get_db)
):
    rec = db.query(CurriculumRecordDB).filter_by(id=record_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found")
    if rec.record_type == "assessment":
        raise HTTPException(409, "Verify assessment items from the question bank.")
    rec.status = payload.status
    rec.verified_by = _author(payload.verified_by, user)
    rec.verification_notes = payload.verification_notes
    rec.verified_at = rec.updated_at = utcnow()
    db.commit()
    return {"message": f"Record {record_id} marked as {payload.status}", "record": record_to_dict(rec),
            "record_type": rec.record_type}


@router.post("/knowledge-graph/concept/create", status_code=201)
def create_concept(payload: ConceptCreateRequest, user: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    ch = find_chapter(db, payload.chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail=f"Chapter {payload.chapter_id} not found")
    prefix = ch.prefix

    if payload.id:
        cid = payload.id.strip().upper()
    else:
        nums = []
        for (rid,) in db.query(CurriculumRecordDB.id).filter(
            CurriculumRecordDB.record_type == "concept", CurriculumRecordDB.prefix == prefix
        ):
            tail = rid.split("-")[-1]
            if tail.isdigit():
                nums.append(int(tail))
        cid = f"{prefix}-{max(nums, default=0) + 1:02d}"
    if db.query(CurriculumRecordDB).filter_by(id=cid).first():
        raise HTTPException(status_code=409, detail=f"Concept ID {cid} already exists.")

    prereqs = list(dict.fromkeys(p.strip() for p in (payload.prerequisites or []) if p.strip()))
    missing = [p for p in prereqs if not concept_exists(db, p)]
    if missing:
        raise HTTPException(status_code=422, detail=f"Unknown prerequisite concept(s): {', '.join(missing)}")

    author = _author(payload.author, user)
    now = utcnow()
    concept = CurriculumRecordDB(
        id=cid, record_type="concept", chapter_id=ch.id, prefix=prefix,
        name=payload.name.strip(), description=payload.description.strip(),
        domain=payload.domain or ch.domain, class_level=payload.class_level or ch.class_level,
        subject=payload.subject or ch.subject, status="verified", verified_by=author, verified_at=now,
    )
    db.add(concept)

    created_edges = []
    for pid in prereqs:
        edge = CurriculumRecordDB(
            id=f"{pid}__{cid}", record_type="edge", prefix=prefix,
            name=f"Prerequisite: {pid} -> {cid}", source_or_target=f"{pid} -> {cid}",
            relation="prerequisite_for", description=f"Understanding of {pid} is required before {cid}.",
            status="verified", verified_by=author, verified_at=now,
        )
        db.add(edge)
        created_edges.append(edge)

    db.commit()
    return {
        "message": f"Concept {cid} created.",
        "concept": record_to_dict(concept),
        "created_edges": [record_to_dict(e) for e in created_edges],
    }


def _creates_cycle(db: Session, src: str, tgt: str) -> bool:
    """True if tgt already (transitively) leads to src via dependency edges."""
    graph: Dict[str, Set[str]] = defaultdict(set)
    for st, relation in db.query(CurriculumRecordDB.source_or_target, CurriculumRecordDB.relation).filter(
        CurriculumRecordDB.record_type == "edge"
    ):
        parsed = parse_edge(st)
        if parsed and (relation or "") in DEPENDENCY_RELATIONS:
            graph[parsed[0]].add(parsed[1])
    stack, seen = [tgt], set()
    while stack:
        node = stack.pop()
        if node == src:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(graph.get(node, ()))
    return False


@router.post("/knowledge-graph/edge/create", status_code=201)
def create_edge(payload: EdgeCreateRequest, user: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    src = payload.source_id.strip().upper()
    tgt = payload.target_id.strip().upper()
    if src == tgt:
        raise HTTPException(status_code=422, detail="An edge cannot connect a concept to itself")
    for cid in (src, tgt):
        if not concept_exists(db, cid):
            raise HTTPException(status_code=422, detail=f"Unknown concept: {cid}")
    source_or_target = f"{src} -> {tgt}"
    edge_id = f"{src}__{tgt}"
    exists = db.query(CurriculumRecordDB).filter(
        CurriculumRecordDB.record_type == "edge",
        (CurriculumRecordDB.id == edge_id) | (CurriculumRecordDB.source_or_target == source_or_target),
    ).first()
    if exists:
        raise HTTPException(status_code=409, detail=f"Edge {source_or_target} already exists.")
    relation = payload.relation or "prerequisite_for"
    if relation in DEPENDENCY_RELATIONS and _creates_cycle(db, src, tgt):
        raise HTTPException(status_code=422, detail=f"Edge {source_or_target} would create a dependency cycle")

    edge = CurriculumRecordDB(
        id=edge_id, record_type="edge", prefix=record_prefix(tgt),
        name=f"Correlation: {source_or_target}", source_or_target=source_or_target, relation=relation,
        description=payload.description or f"Mastering {src} unlocks {tgt}.",
        status="verified", verified_by=_author(payload.author, user), verified_at=utcnow(),
    )
    db.add(edge)
    db.commit()
    return {"message": f"Edge {source_or_target} created.", "edge": record_to_dict(edge)}


@router.post("/knowledge-graph/concept/{concept_id}/resource", status_code=201)
def add_concept_resource(
    concept_id: str, payload: ResourceCreateRequest, user: UserDB = Depends(require_editor), db: Session = Depends(get_db)
):
    """Attaches a concept video or interactive activity (a link) to a concept's learning module."""
    concept = db.query(CurriculumRecordDB).filter_by(id=concept_id, record_type="concept").first()
    if not concept:
        raise HTTPException(status_code=404, detail="Concept not found")
    now = utcnow()
    rec = CurriculumRecordDB(
        id=f"RES-{concept_id}-{uuid.uuid4().hex[:6]}",
        record_type="resource",
        chapter_id=concept.chapter_id,
        prefix=concept.prefix,
        name=payload.title,
        description=payload.description,
        source_or_target=concept_id,
        relation=payload.kind,
        evidence_or_trigger=str(payload.url),
        class_level=concept.class_level,
        subject=concept.subject,
        status="verified",
        verified_by=user.full_name,
        verified_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(rec)
    db.commit()
    return {"message": "Resource added.", "resource": record_to_dict(rec)}


@router.delete("/knowledge-graph/record/{record_id}")
def delete_knowledge_graph_record(record_id: str, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    rec = db.query(CurriculumRecordDB).filter_by(id=record_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Record {record_id} not found")
    record_type = rec.record_type
    if record_type == "assessment":
        raise HTTPException(409, "Delete assessment items from the question bank.")
    db.delete(rec)

    removed_edges = 0
    if record_type == "concept":
        _delete_concept_questions(db, [record_id])
        for e in db.query(CurriculumRecordDB).filter_by(record_type="edge").all():
            parsed = parse_edge(e.source_or_target)
            if parsed and record_id in parsed:
                db.delete(e)
                removed_edges += 1
    db.commit()
    return {"message": f"Record {record_id} deleted.", "record_type": record_type, "removed_edges_count": removed_edges}


@router.post("/knowledge-graph/bloom/suggest")
def suggest_bloom(body: BloomSuggestionRequest, user=Depends(require_editor)):
    """Do not transmit student records or let a model approve a question."""
    try:
        return ai_content.suggest_bloom(body.prompt, body.choices)
    except ai_content.AIUnavailable as e:
        raise HTTPException(503, "Gemini could not suggest a skill. Choose one manually.") from e


def _confirm(level, objective, solution):
    if level not in ai_content.MCQ_LEVELS:
        raise HTTPException(422, "Confirm a multiple-choice Bloom level. Use a written task for Create.")
    if not (objective or "").strip() or not any(s.strip() for s in (solution or [])):
        raise HTTPException(422, "Add a learning objective and worked solution before approval.")


def _validate_question(payload: CustomQuestionCreateRequest) -> None:
    """A question whose options include the same answer twice (1/2 and 3/6) would mark a right answer wrong."""
    if isinstance(payload, CustomQuestionCreateRequest) and payload.bloom_level and (
            not (payload.learning_objective or "").strip() or not any(s.strip() for s in payload.solution_steps)):
        raise HTTPException(422, "Include an objective and worked solution when confirming a Bloom level.")
    problem = validation_issue(payload)
    if problem:
        raise HTTPException(status_code=422, detail=problem)


@router.post("/knowledge-graph/question/create", status_code=201)
def create_custom_question(
    payload: CustomQuestionCreateRequest, user: UserDB = Depends(require_editor), db: Session = Depends(get_db)
):
    """Saves a teacher-authored question to the question bank and logs an assessment spec."""
    _validate_question(payload)
    _confirm(payload.bloom_level, payload.learning_objective, payload.solution_steps)
    if not concept_exists(db, payload.concept_id):
        raise HTTPException(status_code=422, detail=f"Unknown concept: {payload.concept_id}")
    concept_rec = db.query(CurriculumRecordDB).filter_by(id=payload.concept_id).first()
    ensure_alignment(db, payload, concept_rec)
    q_id = f"q_custom_{uuid.uuid4().hex[:8]}"
    spec_id = f"AS-CUSTOM-{uuid.uuid4().hex[:6].upper()}"
    author = _author(payload.author, user)

    question = Question(
        id=q_id,
        concept_id=payload.concept_id,
        concept_name=concept_rec.name if concept_rec else payload.title,
        chapter_id=payload.chapter_id or (concept_rec.chapter_id if concept_rec else None),
        title=payload.title,
        prompt=payload.prompt,
        # Namespace option ids by question so they are unique across the bank.
        options=[o.model_copy(update={"id": f"{q_id}_{o.id}"}) for o in payload.options],
        difficulty=payload.difficulty,
        category=payload.category,
        bloom_level=payload.bloom_level,
        bloom_source="teacher" if payload.bloom_level else "suggested",
        learning_objective=(payload.learning_objective or "").strip() or None,
        benchmark_seconds=payload.benchmark_seconds or 120,
        solution_steps=payload.solution_steps,
    )
    row = question_to_db(question)
    row.learning_objective = (payload.learning_objective or "").strip() or None
    db.add(row)

    spec = CurriculumRecordDB(
        id=spec_id, record_type="assessment", prefix=record_prefix(payload.concept_id),
        name=payload.title, source_or_target=payload.concept_id, relation="assesses",
        description=payload.prompt,
        evidence_or_trigger=spec_evidence(q_id, [o.text for o in payload.options]),
        intervention_or_followup=payload.scoring_cautions or "Scored according to teacher distractor rubric.",
        status="verified", verified_by=author, verified_at=utcnow(),
    )
    db.add(spec)
    db.commit()
    return {
        "message": "Question saved to the question bank.",
        "question_id": q_id,
        "assessment_id": spec_id,
        "question": question.model_dump(mode="json"),
        "record": record_to_dict(spec),
    }


def _delete_concept_questions(db: Session, concept_ids: List[str]) -> int:
    """Removes the bank questions of deleted concepts together with their review records."""
    specs = question_specs(db, concept_ids)
    n = 0
    for dq in db.query(QuestionDB).filter(QuestionDB.concept_id.in_(concept_ids)).all():
        if dq.id in specs:
            db.delete(specs[dq.id])
        db.delete(dq)
        n += 1
    return n


def _question_view(dq: QuestionDB, spec: Optional[CurriculumRecordDB]) -> dict:
    status = spec.status if spec else "verified"
    question = question_from_db(dq)
    issue = validation_issue(question)
    return {
        **question.model_dump(mode="json"),
        "validation_issue": issue,
        "original_id": dq.original_id, "shared": dq.school_id is None,
        "status": status,
        "source": "ai" if dq.id.startswith(("q_ai_", "q_prac_")) else "sample" if dq.id.startswith("q_smp_")
        else "teacher" if dq.id.startswith("q_custom_") else "seed",
        "use": "practice" if dq.category == PRACTICE_CATEGORY else "test",
        "in_use": not issue and usable_status(status),
        "review_notes": (spec.verification_notes or "") if spec else "",
        "reviewed_by": (spec.verified_by or "") if spec else "",
    }


@router.get("/knowledge-graph/bloom/batch")
def classification_progress(chapter_id: Optional[str] = None, user=Depends(require_editor), db: Session = Depends(get_db)):
    return skill_proposals.batch_status(db, user, chapter_id)


@router.post("/knowledge-graph/bloom/batch")
def classify_next(ids: List[str] = Body(min_length=1, max_length=skill_proposals.BATCH_SIZE),
                  chapter_id: Optional[str] = None, user=Depends(require_editor), db: Session = Depends(get_db)):
    return skill_proposals.batch_status(db, user, chapter_id, ids=ids)


@router.get("/knowledge-graph/questions")
def list_custom_questions(
    concept_id: Optional[str] = Query(None), chapter_id: Optional[str] = Query(None, max_length=64),
    _: UserDB = Depends(require_editor), db: Session = Depends(get_db),
):
    """Staff view of the database question bank (with answers and review status), for one concept or one chapter."""
    q = db.query(QuestionDB)
    concept_ids: Optional[List[str]] = [concept_id] if concept_id else None
    if chapter_id and not concept_id:
        concept_ids = [c.id for c in _chapter_concepts(db, _chapter_or_404(db, chapter_id))]
    if concept_ids is not None:
        q = q.filter(QuestionDB.concept_id.in_(concept_ids))
    specs = question_specs(db, concept_ids)
    rows = q.order_by(QuestionDB.id).all()
    views = annotate_bank(db, [_question_view(dq, specs.get(dq.id)) for dq in rows])
    return skill_proposals.review_rows(db, _, rows, views)


def _get_question(db: Session, question_id: str) -> QuestionDB:
    dq = db.query(QuestionDB).filter_by(id=question_id).first()
    if not dq:
        raise HTTPException(status_code=404, detail="Question not found in the question bank")
    return dq


def _writable_question(db, question_id, user):
    """A school review shadows a shared item only within this school, including held-back items."""
    dq = _get_question(db, question_id)
    if user.role == "SUPER_ADMIN" or dq.school_id:
        return dq
    copy = question_to_db(question_from_db(dq))
    copy.id = "q_local_" + uuid.uuid4().hex
    copy.original_id = dq.id
    copy.school_id = user.school_id
    db.add(copy)
    return copy


def _spec_for(db: Session, dq: QuestionDB, user: UserDB) -> CurriculumRecordDB:
    """The question's review record; created on demand for questions that never had one."""
    spec = question_specs(db, [dq.concept_id]).get(dq.id)
    if spec is None:
        spec = CurriculumRecordDB(
            id=f"AS-Q-{uuid.uuid4().hex[:8].upper()}", record_type="assessment", prefix=record_prefix(dq.concept_id),
            name=dq.title, source_or_target=dq.concept_id, relation="assesses", description=dq.prompt,
            evidence_or_trigger=spec_evidence(dq.id, [o.get("text", "") for o in (dq.options or [])]),
            status="verified", verified_by=_author(None, user), verified_at=utcnow(),
        )
        db.add(spec)
    return spec


@router.put("/knowledge-graph/question/{question_id}")
def update_question(
    question_id: str, payload: CustomQuestionCreateRequest, user: UserDB = Depends(require_editor),
    db: Session = Depends(get_db),
):
    """Replaces a bank question's content. A teacher saving an edit counts as approving it."""
    _validate_question(payload)
    _confirm(payload.bloom_level, payload.learning_objective, payload.solution_steps)
    dq = _writable_question(db, question_id, user)
    if payload.concept_id != dq.concept_id and not concept_exists(db, payload.concept_id):
        raise HTTPException(status_code=422, detail=f"Unknown concept: {payload.concept_id}")
    spec = _spec_for(db, dq, user)
    concept_rec = db.query(CurriculumRecordDB).filter_by(id=payload.concept_id).first()

    ensure_alignment(db, payload, concept_rec, exclude=question_id)
    question_id = dq.id
    if "bloom_level" in payload.model_fields_set:
        dq.bloom_level = payload.bloom_level
    if "learning_objective" in payload.model_fields_set:
        dq.learning_objective = (payload.learning_objective or "").strip() or None
    dq.benchmark_seconds = payload.benchmark_seconds or dq.benchmark_seconds
    options = []
    for letter, o in zip("ABCDEF", payload.options, strict=False):
        oid = o.id if o.id.startswith(f"{question_id}_") else f"{question_id}_{o.id}"
        options.append(o.model_copy(update={"id": oid, "key": letter}).model_dump(mode="json"))
    if len({o["id"] for o in options}) != len(options):
        raise HTTPException(status_code=422, detail="Option ids must be unique")

    dq.concept_id = payload.concept_id
    if concept_rec:
        dq.concept_name = concept_rec.name
        dq.chapter_id = payload.chapter_id or concept_rec.chapter_id or dq.chapter_id
    dq.title, dq.prompt = payload.title, payload.prompt
    dq.difficulty, dq.category = payload.difficulty, payload.category
    dq.options, dq.solution_steps = options, payload.solution_steps

    spec.name, spec.description = payload.title, payload.prompt
    spec.source_or_target, spec.prefix = payload.concept_id, record_prefix(payload.concept_id)
    spec.evidence_or_trigger = spec_evidence(question_id, [o.text for o in payload.options])
    spec.status, spec.verified_by = "verified", _author(payload.author, user)
    spec.verification_notes = "Edited and approved by a teacher."
    spec.verified_at = spec.updated_at = utcnow()
    db.commit()
    return {"message": "Question updated.", "question": _question_view(dq, spec)}


@router.post("/knowledge-graph/question/{question_id}/status")
def set_question_status(
    question_id: str, payload: QuestionStatusRequest, user: UserDB = Depends(require_editor),
    db: Session = Depends(get_db),
):
    """Approve a question (verified), or pull it out of tests and practice (needs_revision)."""
    dq = _writable_question(db, question_id, user)
    spec = _spec_for(db, dq, user)
    if payload.status == "verified":
        _validate_question(question_from_db(dq))
        level = payload.bloom_level or dq.bloom_level
        objective = payload.learning_objective or dq.learning_objective
        _confirm(level, objective, dq.solution_steps)
        dq.bloom_level, dq.learning_objective = level, objective.strip()
    spec.status = payload.status
    spec.verified_by = _author(None, user)
    spec.verification_notes = payload.notes or ""
    spec.verified_at = spec.updated_at = utcnow()
    db.commit()
    return {"message": f"Question marked as {payload.status}.", "question": _question_view(dq, spec)}


@router.delete("/knowledge-graph/question/{question_id}")
def delete_question(question_id: str, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    """Removes a question from the bank. Tests already issued keep their own copy, so past reports are unaffected."""
    dq = _get_question(db, question_id)
    spec = question_specs(db, [dq.concept_id]).get(dq.id)
    if spec:
        db.delete(spec)
    db.delete(dq)
    db.commit()
    return {"message": "Question deleted."}


# -------------------------------------------------------------
# Chapters: edit, delete, content coverage
# -------------------------------------------------------------
def _chapter_or_404(db: Session, chapter_id: str) -> ChapterDB:
    ch = find_chapter(db, chapter_id)
    if not ch:
        raise HTTPException(status_code=404, detail=f"Chapter {chapter_id} not found")
    return ch


def _chapter_concepts(db: Session, ch: ChapterDB) -> List[CurriculumRecordDB]:
    return (
        db.query(CurriculumRecordDB)
        .filter(CurriculumRecordDB.record_type == "concept", CurriculumRecordDB.prefix == ch.prefix)
        .order_by(CurriculumRecordDB.id)
        .all()
    )


@router.put("/curriculum/chapter/{chapter_id}")
def update_chapter(
    chapter_id: str, payload: ChapterUpdateRequest, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)
):
    ch = _chapter_or_404(db, chapter_id)
    if payload.name is not None:
        ch.name = payload.name.strip()
    if payload.number is not None:
        ch.number = payload.number
    if payload.domain is not None:
        ch.domain = payload.domain
    db.commit()
    return {"message": "Chapter updated.", "chapter": chapter_to_dict(ch)}


@router.delete("/curriculum/chapter/{chapter_id}")
def delete_chapter(chapter_id: str, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    """Deletes a chapter with its concepts, links and questions. Refused once students have been tested on it."""
    ch = _chapter_or_404(db, chapter_id)
    concepts = _chapter_concepts(db, ch)
    ids = [c.id for c in concepts]
    taken = db.query(func.count(AssessmentAttemptDB.id)).filter(
        (AssessmentAttemptDB.selected_chapter_id == ch.id)
        | (AssessmentAttemptDB.selected_concept_id.in_(ids or ["__none__"]))
    ).scalar()
    if taken:
        raise HTTPException(
            status_code=409,
            detail=f"{taken} test(s) have been taken on this chapter, so it cannot be deleted. Rename it instead.",
        )
    id_set = set(ids)
    removed_questions = _delete_concept_questions(db, ids) if ids else 0
    for rec in db.query(CurriculumRecordDB).filter(CurriculumRecordDB.record_type != "concept").all():
        if rec.record_type == "edge":
            parsed = parse_edge(rec.source_or_target)
            if parsed and (parsed[0] in id_set or parsed[1] in id_set):
                db.delete(rec)
        else:
            targets = parse_targets(rec.source_or_target)
            if targets and targets <= id_set:
                db.delete(rec)
    for c in concepts:
        db.delete(c)
    db.delete(ch)
    db.commit()
    return {"message": f"Chapter {ch.id} deleted.", "removed_concepts": len(ids), "removed_questions": removed_questions}


@router.get("/knowledge-graph/chapter/{chapter_id}/coverage")
def chapter_coverage(chapter_id: str, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    """Per concept: how many real test and practice questions exist, and how many are waiting for review."""
    ch = _chapter_or_404(db, chapter_id)
    concepts = _chapter_concepts(db, ch)
    ids = [c.id for c in concepts]
    specs = question_specs(db, ids) if ids else {}
    stats: Dict[str, Dict[str, int]] = {cid: {"test": 0, "practice": 0, "draft": 0, "needs_revision": 0} for cid in ids}
    if ids:
        for dq in db.query(QuestionDB).filter(QuestionDB.concept_id.in_(ids)).all():
            status = specs[dq.id].status if dq.id in specs else "verified"
            row = stats[dq.concept_id]
            if validation_issue(question_from_db(dq)):
                row["needs_revision"] += 1
                continue
            if status in ("draft", "needs_revision"):
                row[status] += 1
            if usable_status(status):
                row["practice" if dq.category == PRACTICE_CATEGORY else "test"] += 1
    usable_tests = sum(r["test"] for r in stats.values())
    return {
        "chapter": chapter_to_dict(ch),
        "ai_available": bool(gemini_service.api_key),
        "review_required": settings.AI_QUESTIONS_REQUIRE_REVIEW,
        "min_real_questions": settings.MIN_REAL_QUESTIONS_PER_TEST,
        "usable_test_questions": usable_tests,
        "uses_placeholders": usable_tests < settings.MIN_REAL_QUESTIONS_PER_TEST
        or any(r["test"] < 2 for r in list(stats.values())[:6]),
        "concepts": [{**record_to_dict(c), "questions": stats[c.id]} for c in concepts],
    }


@router.post("/knowledge-graph/chapter/{chapter_id}/questions/approve-drafts")
def approve_chapter_drafts(chapter_id: str, user: UserDB = Depends(require_editor), db: Session = Depends(get_db)):
    """Only previously confirmed items can be approved in bulk."""
    ch = _chapter_or_404(db, chapter_id)
    ids = [c.id for c in _chapter_concepts(db, ch)]
    now = utcnow()
    n = 0
    specs = question_specs(db, ids) if ids else {}
    for dq in db.query(QuestionDB).filter(QuestionDB.concept_id.in_(ids)):
        spec = specs.get(dq.id)
        if (spec and spec.status == "draft" and dq.school_id == user.school_id and dq.bloom_level
                and dq.learning_objective and dq.solution_steps and not validation_issue(question_from_db(dq))):
            spec.status, spec.verified_by = "verified", _author(None, user)
            spec.verification_notes = "Approved by a teacher (whole chapter)."
            spec.verified_at = spec.updated_at = now
            n += 1
    db.commit()
    return {"message": f"{n} confirmed question(s) approved. Review any remaining Bloom tags individually.", "approved": n}


# -------------------------------------------------------------
# AI drafting (staff only; every call counts against the Gemini daily limit)
# -------------------------------------------------------------
def _ai_error(e: Exception) -> HTTPException:
    return HTTPException(status_code=503, detail=f"AI drafting is not available right now: {e}")


@router.post("/knowledge-graph/chapter/{chapter_id}/ai/concepts", status_code=201)
def ai_draft_concepts(
    chapter_id: str, payload: AIConceptsRequest, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)
):
    """Asks Gemini to break the chapter into concepts. They are saved as drafts for a teacher to review."""
    ch = _chapter_or_404(db, chapter_id)
    existing = _chapter_concepts(db, ch)
    if len(existing) >= 12:
        raise HTTPException(status_code=409, detail="This chapter already has 12 or more concepts.")
    try:
        drafts = ai_content.suggest_concepts(
            ch.name, ch.class_level or 6, ch.subject or "Mathematics", [c.name for c in existing], payload.count
        )
    except ai_content.AIUnavailable as e:
        raise _ai_error(e) from e

    nums = [int(c.id.split("-")[-1]) for c in existing if c.id.split("-")[-1].isdigit()]
    next_num = max(nums, default=0) + 1
    now = utcnow()
    created: List[CurriculumRecordDB] = []
    edges = 0
    for d in drafts:
        cid = f"{ch.prefix}-{next_num:02d}"
        while db.query(CurriculumRecordDB.id).filter_by(id=cid).first():
            next_num += 1
            cid = f"{ch.prefix}-{next_num:02d}"
        next_num += 1
        rec = CurriculumRecordDB(
            id=cid, record_type="concept", chapter_id=ch.id, prefix=ch.prefix, name=d["name"],
            description=d["description"], domain=ch.domain, class_level=ch.class_level, subject=ch.subject,
            status="draft", verified_by=ai_content.AI_AUTHOR, verification_notes="Drafted by AI; not yet reviewed.",
        )
        db.add(rec)
        db.flush()
        for idx in d["builds_on"]:
            src = created[idx].id
            db.add(CurriculumRecordDB(
                id=f"{src}__{cid}", record_type="edge", prefix=ch.prefix, name=f"Prerequisite: {src} -> {cid}",
                source_or_target=f"{src} -> {cid}", relation="prerequisite_for",
                description=f"{created[idx].name} is needed before {d['name']}.",
                status="draft", verified_by=ai_content.AI_AUTHOR, created_at=now,
            ))
            edges += 1
        created.append(rec)
    db.commit()
    return {"message": f"{len(created)} concept(s) drafted.", "concepts": [record_to_dict(c) for c in created],
            "created_edges": edges}


@router.post("/knowledge-graph/concept/{concept_id}/ai/questions", status_code=201)
def ai_draft_questions(
    concept_id: str, payload: AIQuestionsRequest, _: UserDB = Depends(require_editor), db: Session = Depends(get_db)
):
    """
    Asks Gemini to write test and practice questions for one concept, then has a second pass solve them blind.
    Questions the second pass disagrees with are discarded. Uses two Gemini calls.
    """
    rec = db.query(CurriculumRecordDB).filter_by(id=concept_id, record_type="concept").first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Concept {concept_id} not found")
    existing = db.query(QuestionDB.prompt).filter(QuestionDB.concept_id == concept_id).all()
    if len(existing) >= 60:
        raise HTTPException(status_code=409, detail="This concept already has 60 questions. Delete some first.")
    ch = db.query(ChapterDB).filter_by(prefix=rec.prefix).first() if rec.prefix else None
    concept = {"id": rec.id, "name": rec.name, "description": rec.description or rec.name,
               "chapter_id": rec.chapter_id or (ch.id if ch else None)}
    grade = rec.class_level or (ch.class_level if ch else 6) or 6
    subject = rec.subject or (ch.subject if ch else "Mathematics") or "Mathematics"
    try:
        written, stats = ai_content.write_questions(
            concept, grade, subject, [p for (p,) in existing], payload.test_count, payload.practice_count
        )
    except ai_content.AIUnavailable as e:
        raise _ai_error(e) from e

    now = utcnow()
    saved = []
    for question, checked in written:
        dq = question_to_db(question)
        db.add(dq)
        spec = CurriculumRecordDB(
            id=f"AS-AI-{uuid.uuid4().hex[:8].upper()}", record_type="assessment", prefix=record_prefix(concept_id),
            name=question.title, source_or_target=concept_id, relation="assesses", description=question.prompt,
            evidence_or_trigger=spec_evidence(question.id, [o.text for o in question.options]),
            intervention_or_followup="AI-written question; distractors are tagged with the mistake they represent.",
            status="draft" if checked else "needs_revision", verified_by=ai_content.AI_AUTHOR, verified_at=now,
            verification_notes=(
                "AI-written. A second AI pass solved it independently and agreed with the answer key."
                if checked else "AI-written. The automatic answer check could not run - review before use."
            ),
        )
        db.add(spec)
        saved.append((dq, spec))
    db.commit()
    return {
        "message": f"{len(saved)} question(s) added." + (
            f" {stats['rejected_by_check']} discarded by the answer check." if stats["rejected_by_check"] else ""),
        "stats": stats,
        "questions": [_question_view(dq, spec) for dq, spec in saved],
    }
