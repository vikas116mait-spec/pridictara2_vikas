"""Evidence rules shared by student reports and teaching dashboards."""

from app.services.graph import canonical_id


def comparison_key(report):
    """A narrower topic retake must never be compared with a whole chapter or another grade."""
    attempt = report.attempt
    if not attempt:
        return ("missing", report.id)
    scope = (report.grade_level, (report.subject or "").strip().casefold())
    if attempt.chapter_ids:
        return (*scope, "chapters", tuple(sorted(set(attempt.chapter_ids))))
    if attempt.selected_concept_id:
        return (*scope, "topic", canonical_id(attempt.selected_concept_id))
    if attempt.selected_chapter_id:
        return (*scope, "chapter", attempt.selected_chapter_id)
    return (*scope, "assessment", attempt.assessment_id)


def scoped_accuracy(report, only=None):
    """Weight the selected concepts by their question counts, ignoring other chapters."""
    if only is None:
        return (report.evidence_summary or {}).get("accuracy")
    scores = [(d["accuracy"], len(d.get("supporting_question_ids") or []))
              for d in report.diagnoses_matrix or [] if isinstance(d, dict) and d.get("concept_id")
              and canonical_id(d["concept_id"]) in only and d.get("accuracy") is not None]
    total = sum(n for _, n in scores)
    return round(sum(acc * n for acc, n in scores) / total, 2) if total else None


def confirms_recovery(report, diagnosis):
    """A regular test, an uncertain attempt or a legacy score alone cannot close a gap."""
    if not report.attempt or not report.attempt.is_reassessment or diagnosis.get("status") != "mastered":
        return False
    if ((report.evidence_summary or {}).get("session_quality") or {}).get("doubtful"):
        return False
    independent = set(diagnosis.get("independent_question_ids") or [])
    n = len(independent)
    return (n >= 3 and diagnosis.get("independent_correct", 0) / n >= diagnosis.get("mastery_threshold", 0.75)
            and diagnosis.get("evidence_status") == "sufficient")


def gap_state(reports, only=None, since=None):
    """Chronological replay. Keep weak topics open until a qualifying later reassessment."""
    opened, recovered = {}, set()
    for report in reports:
        for d in report.diagnoses_matrix or []:
            if not isinstance(d, dict) or not d.get("concept_id"):
                continue
            cid = canonical_id(d["concept_id"])
            if only is not None and cid not in only:
                continue
            if d.get("status") == "weak":
                opened[cid] = report.created_at
                recovered.discard(cid)
            elif (cid in opened and report.created_at and opened[cid] and report.created_at > opened[cid]
                  and confirms_recovery(report, d)):
                del opened[cid]
                if since is None or report.created_at >= since:
                    recovered.add(cid)
    return set(opened), recovered
