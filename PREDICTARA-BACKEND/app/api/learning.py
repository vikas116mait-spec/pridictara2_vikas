from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import literal
from sqlalchemy.orm import Session

from app.api.deps import STAFF_ROLES, activity_visible, ensure_can_view_student, get_current_user
from app.core.database import get_db, iso, utcnow
from app.data.seed_data import LEARNING_MODULES_DB
from app.models.db_models import (
    AssessmentAttemptDB,
    AssessmentSessionDB,
    AttemptEvidenceDB,
    CurriculumRecordDB,
    DiagnosticReportDB,
    ModuleCompletionDB,
    PracticeAttemptDB,
    UserDB,
)
from app.models.schemas import ModuleCompletionRequest, PracticeAttemptRequest, PracticeHintRequest
from app.services.graph import (
    canonical_id,
    concept_exists,
    concept_metadata,
    linked_records_by_type,
    seed_alias_of,
    upstream_map,
)
from app.services.question_bank import (
    DIFFICULTIES,
    UNSURE,
    bank_questions,
    canonical,
    correct_option,
    find_practice_question,
    find_question,
    grade,
    practice_sets,
    to_public,
)
from app.services.sessions import open_question_ids

router = APIRouter(tags=["learning"])


def _module_public(module) -> dict:
    data = module.model_dump(mode="json")
    data["concept_id"] = canonical_id(module.concept_id)
    data["practice_questions"] = [to_public(canonical(q)) for q in module.practice_questions]
    return data


@router.get("/learning/modules")
def get_all_learning_modules(_: UserDB = Depends(get_current_user)):
    return {canonical_id(k): _module_public(v) for k, v in LEARNING_MODULES_DB.items()}


@router.get("/learning/module/{concept_id}")
def get_learning_module_by_concept(concept_id: str, _: UserDB = Depends(get_current_user)):
    module = LEARNING_MODULES_DB.get(seed_alias_of(concept_id) or concept_id)
    if not module:
        raise HTTPException(status_code=404, detail=f"No learning module for concept '{concept_id}'")
    return _module_public(module)


def _worked_examples_from_history(db: Session, user_id: str, concept_ids: List[str]) -> Dict[str, List[dict]]:
    """
    Worked examples taken from questions the student has already answered in a finished test, mistakes first.
    Their answers were shown in that test's answer review, so nothing a future test relies on is revealed.
    """
    wanted = set(concept_ids)
    out: Dict[str, List[dict]] = {cid: [] for cid in wanted}
    attempts = (
        db.query(AssessmentAttemptDB.id, AssessmentAttemptDB.session_id)
        .filter(AssessmentAttemptDB.user_id == user_id, AssessmentAttemptDB.session_id.isnot(None))
        .order_by(AssessmentAttemptDB.completed_at.desc())
        .limit(6)
        .all()
    )
    if not attempts or not wanted:
        return out
    sessions = dict(
        db.query(AssessmentSessionDB.id, AssessmentSessionDB.questions)
        .filter(AssessmentSessionDB.id.in_([sid for _, sid in attempts]))
        .all()
    )
    evidence_of: Dict[str, list] = {}
    for ev in db.query(AttemptEvidenceDB.attempt_id, AttemptEvidenceDB.question_id, AttemptEvidenceDB.is_correct).filter(
        AttemptEvidenceDB.attempt_id.in_([aid for aid, _ in attempts])
    ):
        evidence_of.setdefault(ev.attempt_id, []).append(ev)
    seen = set()
    for attempt_id, session_id in attempts:
        questions = {q.get("id"): q for q in (sessions.get(session_id) or [])}
        evidence = evidence_of.get(attempt_id, [])
        for ev in sorted(evidence, key=lambda e: e.is_correct):  # wrong answers first
            q = questions.get(ev.question_id) or {}
            cid = canonical_id(q.get("concept_id"))
            steps = q.get("solution_steps") or []
            if cid not in wanted or ev.question_id in seen or not steps or ev.question_id.startswith("diag_gen_"):
                continue
            right = next((o for o in q.get("options") or [] if o.get("is_correct")), None)
            if not right or len(out[cid]) >= 2:
                continue
            seen.add(ev.question_id)
            out[cid].append({
                "problem": q.get("prompt") or "",
                "step_by_step": list(steps),
                "solution": right.get("text") or "",
                "from_your_test": True,
            })
    return out


# Step-back modules the catalog adds on its own, on top of the ones the diagnostic prescribed.
MAX_EXTRA_MODULES = 3


def _struggling(db: Session, user_id: str, concept_ids: List[str]) -> Dict[str, str]:
    """
    Concepts the student keeps struggling with, and why: a gap that stayed open in a retake, or practice
    that is mostly wrong at the first attempt.
    """
    reasons: Dict[str, str] = {}
    latest = (
        db.query(DiagnosticReportDB.diagnoses_matrix)
        .filter(DiagnosticReportDB.student_id == user_id)
        .order_by(DiagnosticReportDB.created_at.desc())
        .first()
    )
    mastered = set()
    for d in (latest[0] if latest else None) or []:
        if not isinstance(d, dict):
            continue
        if d.get("status") == "mastered":
            mastered.add(canonical_id(d.get("concept_id")))  # the latest diagnostic outranks earlier practice
        if d.get("persistent_gap") and canonical_id(d.get("concept_id")) in concept_ids:
            reasons[canonical_id(d["concept_id"])] = "still a gap after your retake"
    stats: Dict[str, List[int]] = {}
    for cid, ok in db.query(PracticeAttemptDB.concept_id, PracticeAttemptDB.is_correct).filter(
        PracticeAttemptDB.user_id == user_id, PracticeAttemptDB.is_first_attempt.is_(True)
    ):
        cid = canonical_id(cid)
        if cid in concept_ids:
            n = stats.setdefault(cid, [0, 0])
            n[0] += 1
            n[1] += 1 if ok else 0
    for cid, (total, right) in stats.items():
        if cid not in mastered and total >= 4 and right / total < 0.5:
            reasons.setdefault(cid, "practice is still mostly wrong at the first try")
    return reasons


def _module_content(cid: str, name: str, rec: Optional[CurriculumRecordDB], meta: dict) -> dict:
    """Explanation, activity and cautions for a concept, written from the CIG (or the hand-written fraction module)."""
    seed_mod = LEARNING_MODULES_DB.get(seed_alias_of(cid) or cid)
    if seed_mod:
        explanation = seed_mod.micro_explanation
        examples = [we.model_dump() for we in seed_mod.worked_examples]
    else:
        objective = (rec.description or "").strip() if rec else ""
        explanation = (
            f"In this module you will learn to: {objective[0].lower() + objective[1:] if objective else 'work with ' + name}"
        ).rstrip(".") + "."
        examples = []
    return {
        "micro_explanation": explanation,
        "worked_examples": examples,
        "guided_activities": [
            {"activity": i.description or i.intervention_or_followup or "", "success_looks_like": i.evidence_or_trigger or ""}
            for i in meta.get("interventions", []) if (i.description or i.intervention_or_followup)
        ][:2],
        "watch_out_for": [m["name"] for m in meta.get("misconceptions", [])][:3],
    }


def help_record(db: Session, user_id: str, concept_ids: Optional[List[str]] = None) -> Dict[str, dict]:
    """
    Per topic: right answers on the student's own, right after a hint, and right on a fresh question after seeing
    a worked solution, with when each last happened. "Needed a hint on Monday, on their own on Friday."
    """
    q = db.query(PracticeAttemptDB).filter(PracticeAttemptDB.user_id == user_id, PracticeAttemptDB.is_correct.is_(True))
    if concept_ids is not None:
        if not concept_ids:
            return {}
        q = q.filter(PracticeAttemptDB.concept_id.in_(concept_ids))
    out: Dict[str, dict] = {}
    for a in q.order_by(PracticeAttemptDB.created_at):
        level = a.help_level or "on_own"
        rec = out.setdefault(canonical_id(a.concept_id), {"on_own": 0, "after_hint": 0, "after_solution": 0,
                                                          "last_on_own": None, "last_with_help": None})
        rec[level] = rec.get(level, 0) + 1
        rec["last_on_own" if level == "on_own" else "last_with_help"] = iso(a.created_at)
    return out


def _resources(records: List[CurriculumRecordDB]) -> List[dict]:
    return [
        {"id": r.id, "title": r.name, "url": r.evidence_or_trigger, "kind": r.relation or "video",
         "description": r.description or ""}
        for r in records if r.evidence_or_trigger
    ]


@router.get("/modules/catalog")
def get_modules_catalog(
    user_id: Optional[str] = Query(None, description="Defaults to the caller"),
    concept_ids: Optional[str] = Query(None, description="Comma-separated concept ids"),
    current: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Personalised modules, each mapped to one CIG concept: explanation, guided activity, worked examples, videos a
    teacher attached, 4-tier practice and completion status. When the student keeps struggling with a concept, the
    modules of its prerequisites are added in front of it.
    """
    target_user = user_id or current.id
    ensure_can_view_student(db, current, target_user)

    raw = [c.strip() for c in concept_ids.split(",") if c.strip()] if concept_ids else list(LEARNING_MODULES_DB)
    requested = list(dict.fromkeys(canonical_id(c) for c in raw))[:40]

    allowed = None
    if current.role == "TEACHER" and current.id != target_user:
        allowed = {cid for (cid,) in db.query(CurriculumRecordDB.id).filter(
            activity_visible(db, current, literal(target_user), CurriculumRecordDB.id))}
        requested = [cid for cid in requested if cid in allowed]

    # Extra prerequisite modules for concepts the student keeps struggling with.
    struggling = _struggling(db, target_user, requested)
    upstream = upstream_map(db, list(struggling))
    ordered: List[dict] = []
    placed = set()
    extras = 0
    for cid in requested:
        for pid in upstream.get(cid, []):
            if allowed is not None and pid not in allowed:
                continue
            if pid not in placed and pid not in requested and extras < MAX_EXTRA_MODULES:
                extras += 1
                placed.add(pid)
                ordered.append({"id": pid, "additional_for": cid, "why": struggling[cid]})
        if cid not in placed:
            placed.add(cid)
            ordered.append({"id": cid, "additional_for": None, "why": None})

    ids = [o["id"] for o in ordered]
    records = {
        r.id: r for r in db.query(CurriculumRecordDB).filter(
            CurriculumRecordDB.id.in_(ids), CurriculumRecordDB.record_type == "concept")
    } if ids else {}
    meta = concept_metadata(db, ids)
    linked = linked_records_by_type(db, ids, ("intervention", "resource"))
    interventions, resources = linked["intervention"], linked["resource"]
    history = _worked_examples_from_history(db, target_user, ids)
    helped = help_record(db, target_user, ids)
    practice = practice_sets(db, ids)
    completions: Dict[str, ModuleCompletionDB] = {}
    for c in db.query(ModuleCompletionDB).filter_by(user_id=target_user):
        completions[f"mod_{canonical_id(c.concept_id)}"] = c

    modules: List[dict] = []
    for idx, item in enumerate(ordered):
        cid = item["id"]
        module_id = f"mod_{cid}"
        rec = records.get(cid)
        m = meta.get(cid) or {}
        name = rec.name if rec else m.get("name") or cid.replace("_", " ").replace("-", " ").title()
        content = _module_content(cid, name, rec, {**m, "interventions": interventions.get(cid, [])})
        examples = history.get(cid, []) + content["worked_examples"]
        comp = completions.get(module_id)
        links = _resources(resources.get(cid, []))
        modules.append({
            "module_id": module_id,
            "concept_id": cid,
            "concept_name": name,
            "chapter_id": rec.chapter_id if rec else None,
            "order": idx + 1,
            "is_prerequisite": bool(m.get("downstream")),
            "is_additional": bool(item["additional_for"]),
            "additional_reason": (
                f"Added because {(meta.get(item['additional_for']) or {}).get('name', item['additional_for'])} is "
                f"{item['why']}. Securing this first should help."
                if item["additional_for"] else None
            ),
            "needs_teacher_support": cid in struggling,
            "micro_explanation": content["micro_explanation"],
            "guided_activities": content["guided_activities"],
            "watch_out_for": content["watch_out_for"],
            # Videos and interactive activities are links a teacher attaches to the concept; none are built in.
            "resources": links,
            "video_activity": next((r for r in links if r["kind"] == "video"), None),
            "worked_examples": examples[:3],
            "practice_questions": [to_public(q) for q in practice.get(cid, [])],
            "completion_status": comp.status if comp else "pending",
            "progress_percent": comp.progress_percent if comp else 0,
            "completed_at": iso(comp.completed_at) if comp else None,
            "help_record": helped.get(cid),
        })
    return {"modules": modules}


@router.get("/modules/worksheet/{concept_id}")
def get_module_worksheet(
    concept_id: str,
    include_answers: bool = Query(False, description="Staff only: add the answer key"),
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """A printable practice worksheet for one concept: every approved practice question, easiest first."""
    cid = canonical_id(concept_id)
    rec = db.query(CurriculumRecordDB).filter_by(id=cid, record_type="concept").first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    bank = bank_questions(db, [cid], practice=True)
    seed_mod = LEARNING_MODULES_DB.get(seed_alias_of(cid) or "")
    questions = [canonical(q) for q in (seed_mod.practice_questions if seed_mod else [])] + bank
    level = {d: i for i, d in enumerate(DIFFICULTIES)}
    questions.sort(key=lambda q: (level.get(q.difficulty, 1), q.id))
    with_key = include_answers and user.role in STAFF_ROLES
    items = []
    for n, q in enumerate(questions[:20], start=1):
        item = {"number": n, "difficulty": q.difficulty, **to_public(q, shuffle=False)}
        if with_key:
            right = correct_option(q)
            item["answer"] = right.text if right else None
            item["solution_steps"] = q.solution_steps
        items.append(item)
    return {
        "concept_id": cid,
        "concept_name": rec.name,
        "chapter_id": rec.chapter_id,
        "module_id": f"mod_{cid}",
        "title": f"Practice worksheet: {rec.name}",
        "questions": items,
        "has_answer_key": with_key,
    }


@router.post("/modules/complete")
def complete_learning_module(
    payload: ModuleCompletionRequest, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Saves the caller's module progress."""
    now = utcnow()
    # Module ids are derived from the CIG concept id, so every module maps to exactly one concept.
    concept_id = canonical_id(payload.concept_id)
    if not concept_exists(db, concept_id):
        raise HTTPException(status_code=404, detail="Unknown module")
    module_id = f"mod_{concept_id}"
    comp = db.query(ModuleCompletionDB).filter_by(user_id=user.id, module_id=module_id).first()
    if comp is None:
        comp = ModuleCompletionDB(module_id=module_id, user_id=user.id, concept_id=concept_id)
        db.add(comp)
    if comp.status == "completed" and payload.status != "completed":
        # Practising a finished module again never takes the completion away.
        pass
    else:
        comp.status = payload.status
        comp.progress_percent = 100 if payload.status == "completed" else payload.progress_percent
        comp.completed_at = now if payload.status == "completed" else None
    comp.updated_at = now
    db.commit()
    return {
        "status": "SUCCESS",
        "module_id": module_id,
        "completion_status": comp.status,
        "progress_percent": comp.progress_percent,
    }


HELP_LEVELS = {"none": "on_own", "hint": "after_hint", "solution": "after_solution"}
GENERIC_CUE = "Not quite. Read the question again slowly and check each step of your working."


def _practice_question_for(db: Session, user: UserDB, question_id: str):
    question = find_practice_question(db, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="Unknown practice question")
    if question.id in open_question_ids(db, user.id):
        raise HTTPException(status_code=409, detail="This question is part of a test you are taking. Finish the test first.")
    return question


@router.post("/practice/attempt")
def record_practice_attempt(
    payload: PracticeAttemptRequest, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)
):
    """
    Grades a practice answer on the server and records it with the help the student had.

    A wrong first try gets one hint (the mistake that answer usually comes from) and a second try; the right answer
    and the worked solution are shown only after a right answer or a second wrong one.
    """
    question = _practice_question_for(db, user, payload.question_id)
    if payload.selected_option_id == UNSURE:
        raise HTTPException(status_code=422, detail="Ask for the first step instead (POST /practice/hint)")
    is_correct, option = grade(question, payload.selected_option_id)

    is_first = (
        db.query(PracticeAttemptDB.id).filter_by(user_id=user.id, question_id=question.id).first() is None
    )
    help_level = HELP_LEVELS[payload.help]
    if payload.try_number > 1 and help_level == "on_own":
        help_level = "after_hint"  # a retry always follows the hint given after the first try
    db.add(PracticeAttemptDB(
        user_id=user.id,
        module_id=f"mod_{question.concept_id}",
        concept_id=question.concept_id,
        question_id=question.id,
        difficulty=question.difficulty,
        selected_option_id=option.id,
        is_correct=is_correct,
        is_first_attempt=is_first,
        time_spent_seconds=payload.time_spent_seconds,
        try_number=payload.try_number,
        help_level=help_level,
    ))
    db.commit()

    reveal = is_correct or payload.try_number >= 2
    right = correct_option(question)
    return {
        "status": "RECORDED",
        "is_first_attempt": is_first,
        "is_correct": is_correct,
        "difficulty": question.difficulty,
        "try_number": payload.try_number,
        "help_level": help_level,
        # After a wrong first try: a hint and another go, but not the answer.
        "can_retry": not reveal,
        "cue": None if reveal else (option.rationale or GENERIC_CUE),
        # Feedback is revealed only after a right answer or the second try.
        "correct_option_id": (right.id if right else None) if reveal else None,
        "rationale": option.rationale if reveal else None,
        "solution_steps": question.solution_steps if reveal else [],
    }


@router.post("/practice/hint")
def practice_hint(payload: PracticeHintRequest, user: UserDB = Depends(get_current_user), db: Session = Depends(get_db)):
    """For "I'm not sure": the first step of the worked solution, so the student can carry on from there."""
    question = _practice_question_for(db, user, payload.question_id)
    steps = question.solution_steps or []
    return {"question_id": question.id,
            "first_step": steps[0] if len(steps) > 1 else "Start by writing down what the question gives you and what it asks for."}


@router.get("/practice/similar/{question_id}")
def similar_practice_question(
    question_id: str,
    exclude: str = Query("", description="Comma-separated question ids the student has already seen"),
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    A fresh practice question on the same topic (same difficulty when there is one), for after a worked solution:
    can the student now do one on their own?
    """
    question = _practice_question_for(db, user, question_id)
    seen = {question.id} | {x for x in exclude.split(",") if x} | open_question_ids(db, user.id)
    pool = [q for q in bank_questions(db, [question.concept_id], practice=True) if q.id not in seen]
    seed_mod = LEARNING_MODULES_DB.get(seed_alias_of(question.concept_id) or "")
    pool += [canonical(q) for q in (seed_mod.practice_questions if seed_mod else []) if canonical(q).id not in seen]
    if not pool:
        raise HTTPException(status_code=404, detail="There is no other practice question on this topic yet.")
    pool.sort(key=lambda q: (q.difficulty != question.difficulty, q.id))
    return to_public(pool[0])


@router.get("/practice/question/{question_id}")
def get_practice_question(
    question_id: str,
    include_answers: bool = Query(False),
    user: UserDB = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    question = find_question(db, question_id)
    if question is None:
        raise HTTPException(status_code=404, detail="Question not found")
    if include_answers and user.role in STAFF_ROLES:
        return question.model_dump(mode="json")
    return to_public(question)
