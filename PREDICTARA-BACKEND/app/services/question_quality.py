"""Question identity, concept alignment and the teacher's bank review view."""
import re
import unicodedata
from collections import Counter, defaultdict

from fastapi import HTTPException

from app.models.db_models import AssessmentSessionDB, CurriculumRecordDB, QuestionDB
from app.services.graph import upstream_map


def normalized(prompt):
    return " ".join(unicodedata.normalize("NFKC", prompt or "").casefold().split())


def pattern(prompt):
    """Repeated numerical templates are a diversity signal, never proof of a duplicate."""
    return re.sub(r"\d+(?:\.\d+)?", "#", normalized(prompt))


def ensure_alignment(db, payload, concept, exclude=None):
    if concept and (concept.record_type != "concept" or (
            payload.chapter_id and concept.chapter_id and payload.chapter_id != concept.chapter_id)):
        raise HTTPException(422, "Choose the chapter that owns this concept.")
    prompt = normalized(payload.prompt)
    if not prompt:
        raise HTTPException(422, "Enter a question.")
    rows = db.query(QuestionDB.id, QuestionDB.prompt).filter_by(concept_id=payload.concept_id)
    if any(qid != exclude and normalized(text) == prompt for qid, text in rows):
        raise HTTPException(409, "This question already exists for the concept. Edit it instead.")


def annotate_bank(db, rows):
    ids = {r["concept_id"] for r in rows}
    if not ids:
        return rows
    explicit = {qid for (qid,) in db.query(QuestionDB.id).filter(
        QuestionDB.concept_id.in_(ids), QuestionDB.learning_objective.isnot(None))}
    concepts = {r.id: r for r in db.query(CurriculumRecordDB).filter(
        CurriculumRecordDB.record_type == "concept", CurriculumRecordDB.id.in_(ids))}
    upstream = upstream_map(db, ids)
    texts = Counter(normalized(r["prompt"]) for r in rows)
    patterns = Counter((r["concept_id"], pattern(r["prompt"])) for r in rows)
    for r in rows:
        cid = r["concept_id"]
        c = concepts.get(cid)
        if c and c.description and r["id"] not in explicit:
            r["learning_objective"] = c.description.strip() or r["learning_objective"]
        correct = next((o for o in r["options"] if o["is_correct"]), {})
        warnings = []
        if c is None or (c.chapter_id and r["chapter_id"] != c.chapter_id):
            warnings.append("Check concept and chapter mapping")
        if texts[normalized(r["prompt"])] > 1:
            warnings.append("Duplicate wording")
        elif patterns[cid, pattern(r["prompt"])] > 1:
            warnings.append("Similar reasoning template")
        if not r["solution_steps"] and normalized(correct.get("rationale")) in ("", "correct answer.", "correct"):
            warnings.append("Explanation needed")
        if r.get("bloom_source") != "teacher":
            warnings.append("Review suggested Bloom level")
        r.update(grade=c.class_level if c else None, subject=c.subject if c else None,
                 prerequisite_ids=upstream[cid], question_type="single_choice", cognitive_skill=r["category"],
                 review_flags=warnings)
    return rows


def exposures(db, user_id, target):
    """For retakes count delivered questions, never the unseen part of an adaptive pool."""
    seen = defaultdict(set)
    sessions = db.query(AssessmentSessionDB.kind, AssessmentSessionDB.questions, AssessmentSessionDB.state).filter_by(
        user_id=user_id, grade_level=target["grade"], subject=target["subject"], status="submitted")
    for kind, questions, state in sessions.yield_per(25):
        state = state or {}
        shown = {a["question_id"] for a in state.get("answers", [])} | {state.get("current")}
        for q in questions or []:
            if kind != "adaptive" or q["id"] in shown:
                seen["ids"].add(q["id"])
                seen["texts"].add(normalized(q["prompt"]))
    return seen


def unseen(q, seen):
    return q.id not in seen["ids"] and normalized(q.prompt) not in seen["texts"]
