"""Descriptive evidence strength across assessments, distinct from performance and probability."""
from collections import Counter, defaultdict

from sqlalchemy import and_

from app.core.database import utcnow
from app.models.db_models import (
    AssessmentAttemptDB,
    AssessmentSessionDB,
    AttemptEvidenceDB,
    ChapterDB,
    DiagnosticReportDB,
    RetentionCheckDB,
)
from app.services.answer_check import question_problem
from app.services.bloom import LEVELS
from app.services.cognitive import is_rushed
from app.services.question_bank import UNSURE
from app.services.question_quality import normalized
from app.services.retention import check_view

WINDOW = 12
SKILLS = (*LEVELS, "create")


def _strength(n, sessions):
    if n >= 6 and sessions >= 2:
        return "high"
    return "medium" if n >= 3 else "limited" if n else "none"


def aggregate(samples, tests):
    """Use the newest eligible evidence for each prompt. Repeat attempts cannot inflate support."""
    unique, by_skill, chapters = {}, defaultdict(list), defaultdict(list)
    for item in samples:
        identity = normalized(item["prompt"])
        previous = unique.get(identity)
        if identity and (not previous or (item["eligible"] and not previous["eligible"])):
            unique[identity] = item
    for item in unique.values():
        chapter, skill = item["chapter"], item["skill"]
        by_skill[skill].append(item)
        if chapter:
            chapters[chapter].append(item)

    def stats(group):
        clean = [i for i in group if i["eligible"]]
        sessions = len({i["report"] for i in clean})
        return {"n": len(clean), "sessions": sessions, "confidence": _strength(len(clean), sessions),
                "earned": sum(i["earned"] for i in clean), "possible": sum(i["possible"] for i in clean),
                "raw_earned": sum(i["earned"] for i in group), "raw_possible": sum(i["possible"] for i in group),
                "observed": len(group), "provisional": sum(i["provisional"] for i in group)}

    totals = {skill: stats(by_skill[skill]) for skill in SKILLS}
    plan = []
    for skill, group in by_skill.items():
        reliable = [i for i in group if i["eligible"]]
        misses = [i for i in reliable if i["earned"] < i["possible"]]
        if not misses:
            # A specific wrong answer can be revisited without labelling the child.
            misses = [i for i in group if not i["eligible"] and i["missed"]]
        if not misses:
            continue
        topic, count = Counter(i["topic"] for i in misses).most_common(1)[0]
        target = next(i for i in misses if i["topic"] == topic)
        supported = sum(i["topic"] == topic for i in reliable) >= 3 and target["eligible"]
        plan.append({"skill": skill, "concept_id": topic, "name": target["name"],
                     "report_id": target["report"], "missed": count, "supported": supported})
    plan.sort(key=lambda x: (not x["supported"], -x["missed"]))
    return {"tests": tests, "skills": totals, "plan": plan[:3],
            "chapters": [{"id": cid, "cells": {k: stats([i for i in group if i["skill"] == k])
                          for k in SKILLS}} for cid, group in chapters.items()]}


def learning_history(db, report, viewer):
    if not report.student_id:
        return None
    r, a, s, e = DiagnosticReportDB, AssessmentAttemptDB, AssessmentSessionDB, AttemptEvidenceDB
    records = db.query(r.id, r.attempt_id, r.evidence_summary, r.creative_task, s.questions).join(
        a, and_(a.id == r.attempt_id, a.user_id == r.student_id)).join(
        s, and_(s.id == a.session_id, s.user_id == r.student_id)).filter(
        r.student_id == report.student_id, r.grade_level == report.grade_level, r.subject == report.subject,
        r.created_at <= report.created_at)
    if viewer.role == "PARENT":
        records = records.filter(r.moderator_status != "PENDING_REVIEW")
    records = records.order_by(r.created_at.desc(), r.id.desc()).limit(WINDOW).all()
    evidence = defaultdict(dict)
    for item in db.query(e.attempt_id, e.question_id, e.is_correct, e.selected_option_id, e.time_spent_seconds).filter(
            e.attempt_id.in_([row.attempt_id for row in records])):
        evidence[item.attempt_id][item.question_id] = item
    samples = []
    for rid, aid, summary, task, questions in records:
        summary = summary or {}
        doubtful = (summary.get("session_quality") or {}).get("doubtful")
        for q in questions or []:
            ev = evidence[aid].get(q.get("id"))
            if not ev or q.get("bloom_level") not in LEVELS or not q.get("prompt"):
                continue
            opts = q.get("options") or []
            if not opts or question_problem(q["prompt"], [o.get("text", "") for o in opts],
                                             [i for i, o in enumerate(opts) if o.get("is_correct")]):
                continue
            tagged = q.get("bloom_source") == "teacher"
            hinted = ev.question_id in (summary.get("hint_ids") or []) or (
                summary.get("help") or {}).get(ev.question_id) == "hint"
            eligible = bool(tagged and not doubtful and ev.selected_option_id != UNSURE and not hinted
                            and ev.time_spent_seconds and ev.time_spent_seconds > 0
                            and not is_rushed(ev.time_spent_seconds, q.get("benchmark_seconds")))
            samples.append(dict(report=rid, skill=q["bloom_level"], prompt=q["prompt"], chapter=q.get("chapter_id"),
                                topic=q.get("concept_id"), name=q.get("concept_name"), provisional=not tagged,
                                missed=not ev.is_correct and ev.selected_option_id != UNSURE,
                                earned=int(ev.is_correct), possible=1, eligible=eligible))
        if task and "score" in task:
            samples.append(dict(report=rid, skill="create", prompt=task["prompt"], chapter=task.get("chapter_id"),
                                topic=None, name=None, provisional=False, missed=task["score"] < 3,
                                earned=task["score"], possible=3, eligible=True))
    result = aggregate(samples, len(records))
    labels = {ch["id"]: ch for ch in result["chapters"]}
    for cid, name, number in db.query(ChapterDB.id, ChapterDB.name, ChapterDB.number).filter(ChapterDB.id.in_(labels)):
        labels[cid].update(name=name, number=number)
    result["chapters"].sort(key=lambda row: (row.get("number") or 0, row["id"]))
    return result


def report_checks(db, report, viewer):
    c = RetentionCheckDB
    rows = db.query(c).filter((c.source_id == report.id) | (c.result_id == report.id)).order_by(c.day)
    now = utcnow()
    results = []
    for row in rows:
        if viewer.role == "PARENT":
            if report.moderator_status == "PENDING_REVIEW":
                continue
            other = row.source_id if row.result_id == report.id else row.result_id
            if other and not db.query(DiagnosticReportDB.id).filter(
                    DiagnosticReportDB.id == other, DiagnosticReportDB.moderator_status != "PENDING_REVIEW").first():
                continue
        results.append(check_view(row, now))
    return results
