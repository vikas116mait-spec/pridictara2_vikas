"""Use explicit mastery reviews, never infer mastery from a teacher reporting no gap."""
from collections import defaultdict

from app.models.db_models import DiagnosticReportDB, UserDB

CANDIDATES = (0.7, 0.75, 0.8, 0.85, 0.9)


def calibrated_threshold(samples, default):
    """One sample per learner, newest first. Require improvement on a held-out group too."""
    if len(samples) < 30:
        return default
    boundary = len(samples) // 3
    evaluation, train = samples[:boundary], samples[boundary:]
    if any(min(sum(label == k for _, label in group) for k in (True, False)) < 3 for group in (train, evaluation)):
        return default

    def errors(group, cutoff):
        return sum((value >= cutoff) != label for value, label in group)

    best = min((*CANDIDATES, default), key=lambda t: (errors(train, t), abs(t - default)))
    return best if errors(evaluation, best) < errors(evaluation, default) else default


def apply_teacher_reviews(db, meta, user, grade, subject):
    if not user.school_id:
        return
    rows = (db.query(DiagnosticReportDB.student_id, DiagnosticReportDB.teacher_validation,
                     DiagnosticReportDB.diagnoses_matrix)
            .join(UserDB, UserDB.id == DiagnosticReportDB.student_id)
            .filter(UserDB.school_id == user.school_id, UserDB.role == "STUDENT",
                    DiagnosticReportDB.grade_level == grade, DiagnosticReportDB.subject == subject,
                    DiagnosticReportDB.teacher_validation.isnot(None), DiagnosticReportDB.student_id != user.id)
            .order_by(DiagnosticReportDB.created_at.desc()).limit(1000))
    groups = defaultdict(dict)
    for sid, review, matrix in rows:
        ratings = (review or {}).get("mastery") or {}
        if not ratings or review.get("school_id") != user.school_id:
            continue
        for d in matrix or []:
            cid = d.get("concept_id")
            if cid not in meta or cid not in ratings or not d.get("transfer_evidence"):
                continue
            n = len(d.get("independent_question_ids") or [])
            if n < 3 or d.get("evidence_status") != "sufficient":
                continue
            score = min(d["independent_correct"] / n, d["accuracy"])
            groups[cid].setdefault(sid, (score, ratings[cid]))
    for cid, samples in groups.items():
        item = meta[cid]
        default = item["mastery_threshold"]
        cutoff = calibrated_threshold(list(samples.values()), default)
        if cutoff != default:
            item.update(mastery_threshold=cutoff, threshold_source="teacher_calibrated")
