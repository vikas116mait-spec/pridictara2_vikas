from fastapi import APIRouter

from app.api import (
    adaptive,
    ai,
    analytics,
    assessment,
    auth,
    classes,
    curriculum,
    family,
    followups,
    imports,
    learning,
    learning_evidence,
    messages,
    moderator,
    platform,
    reports,
    teacher,
    tutor,
)

api_router = APIRouter()
for module in (auth, platform, assessment, adaptive, reports, moderator, curriculum, learning, learning_evidence, teacher, analytics, tutor, ai, classes, messages, family, imports, followups):
    api_router.include_router(module.router)
