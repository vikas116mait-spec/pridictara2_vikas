"""Request-local catalogue visibility. Background migrations and trusted loaders have separate sessions."""
from fastapi import HTTPException
from sqlalchemy import event, or_, select
from sqlalchemy.orm import with_loader_criteria

from app.models.db_models import ChapterDB, CurriculumRecordDB, ParentStudentLinkDB, QuestionDB, UserDB

CONTENT = (ChapterDB, CurriculumRecordDB, QuestionDB)


def scope_session(db, user):
    if "catalogue" in db.info:
        return
    owner = user.role == "SUPER_ADMIN"
    school = user.school_id
    db.info["catalogue"] = school
    # Platform catalogue editors work on shared material only. Schools see shared + their own.
    criteria = []
    for model in CONTENT:
        rule = model.school_id.is_(None)
        if school:
            rule = or_(rule, model.school_id == school)
        if model is QuestionDB and school:
            versions = QuestionDB.__table__.alias("school_versions")
            hidden = select(versions.c.original_id).where(
                versions.c.school_id == school, versions.c.original_id.isnot(None))
            rule = rule & model.id.not_in(hidden)
        criteria.append(with_loader_criteria(model, rule, include_aliases=True))
    if not owner:
        local = select(UserDB.id).where(UserDB.school_id == school).correlate(None)
        criteria.append(with_loader_criteria(ParentStudentLinkDB,
            ParentStudentLinkDB.parent_id.in_(local) & ParentStudentLinkDB.student_id.in_(local),
            include_aliases=True))

    @event.listens_for(db, "do_orm_execute")
    def apply_limits(state):
        if state.is_select or state.is_delete or state.is_update:
            state.statement = state.statement.options(*criteria)

    @event.listens_for(db, "before_flush")
    def protect_shared(session, context, instances):
        for row in session.new.union(session.dirty).union(session.deleted):
            if not isinstance(row, CONTENT):
                continue
            if not owner and not school:
                raise HTTPException(403, "A school assignment is required to edit the question bank.")
            if row in session.new:
                row.school_id = school
            if row.school_id != school:
                raise HTTPException(403, "Only the platform owner can change shared curriculum. Edit a school copy instead.")
