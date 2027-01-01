"""One in-app update per class, student and completed school week (Monday–Sunday, IST)."""
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal, utcnow
from app.models.db_models import (
    ClassDB,
    ClassMemberDB,
    DiagnosticReportDB,
    MessageDB,
    ParentStudentLinkDB,
    UserDB,
)

IST = timedelta(hours=5, minutes=30)


def previous_week(now):
    local = now + IST
    end = local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=local.weekday()) - IST
    return end - timedelta(days=7), end


def send_week(db, now):
    """Only include results released during the week and after enrolment and opt-in.
    The app has one shared family conversation per student. Never call external channels.
    """
    start, end = previous_week(now)
    sent = 0
    from app.models.db_models import SchoolDB
    for k in db.query(ClassDB).filter(ClassDB.weekly_since < end):
        if k.school_id and not db.get(SchoolDB, k.school_id).active:
            continue
        reports = (db.query(DiagnosticReportDB)
                   .join(ClassMemberDB, ClassMemberDB.student_id == DiagnosticReportDB.student_id)
                   .join(UserDB, UserDB.id == DiagnosticReportDB.student_id)
                   .filter(ClassMemberDB.class_id == k.id, UserDB.role == "STUDENT",
                           UserDB.school_id == k.school_id,
                           DiagnosticReportDB.student_id.in_(db.query(ParentStudentLinkDB.student_id)),
                           DiagnosticReportDB.grade_level == k.grade_level, DiagnosticReportDB.subject == k.subject,
                           DiagnosticReportDB.moderator_status.in_(("APPROVED", "AUTO_DISPATCHED")),
                           DiagnosticReportDB.dispatched_at >= max(start, k.weekly_since),
                           DiagnosticReportDB.dispatched_at >= ClassMemberDB.created_at,
                           DiagnosticReportDB.dispatched_at < end)
                   .order_by(DiagnosticReportDB.dispatched_at.desc(), DiagnosticReportDB.id))
        groups = {}
        for report in reports:
            groups.setdefault(report.student_id, []).append(report)
        for sid, rows in groups.items():
            key = str(uuid5(NAMESPACE_URL, f"predictara/weekly/{k.id}/{sid}/{start.date()}"))
            if db.get(MessageDB, key):
                continue
            latest = rows[0]
            parts = [f"{k.name} · {k.subject} · {(start + IST):%d %b}–{(end + IST - timedelta(days=1)):%d %b}",
                     f"Reports released for {latest.student_name} this week: {len(rows)}."]
            score = (latest.evidence_summary or {}).get("accuracy")
            if isinstance(score, (int, float)):
                parts.append(f"Most recently released skill check: {score:.0%} correct.")
            practice = [d["concept_name"] for d in latest.diagnoses_matrix or []
                        if isinstance(d, dict) and d.get("status") in ("weak", "developing") and d.get("concept_name")]
            if practice:
                parts.append(f"Practise together: {', '.join(practice[:2])}.")
            parts.append("Open the report to see the answers and next steps.")
            try:
                with db.begin_nested():
                    db.add(MessageDB(id=key, student_id=sid, sender_name="Predictara · Weekly summary",
                                     sender_role="TEACHER", kind="progress", body=" ".join(parts), created_at=now))
                    db.flush()
                sent += 1
            except IntegrityError:
                if not db.get(MessageDB, key):  # a different worker may have written this week's message
                    raise
    return sent


def run():
    with SessionLocal.begin() as db:
        return send_week(db, utcnow())


if __name__ == "__main__":
    print(f"Weekly summaries added: {run()}")
