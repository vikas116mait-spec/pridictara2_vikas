from fastapi import APIRouter

from app.api import (
    adaptive,
    ai,
    analytics,
    assessment,
    auth,
    classes,
    curriculum,
    learning,
    messages,
    moderator,
    reports,
    teacher,
    tutor,
)

api_router = APIRouter()
for module in (auth, assessment, adaptive, reports, moderator, curriculum, learning, teacher, analytics, tutor, ai, classes, messages):
    api_router.include_router(module.router)
