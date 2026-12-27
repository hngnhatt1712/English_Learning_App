from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.body_limit import BodyLimitMiddleware
from app.core.concurrency import RequestLimitMiddleware
from app.core.config import settings
from app.core.errors import register_handlers
from app.core.schemas import ApiResponse, ok
from app.core.version import APP_VERSION
from app.database.session import get_db
from app.schemas.health import HealthDto

# Every tag used by a router needs an entry here; CI rejects an undeclared one.
OPENAPI_TAGS = [
    {"name": "system", "description": "Service and database status."},
    {"name": "auth", "description": "Registration, login, logout and password management."},
    {"name": "profile", "description": "Profile and selected level of the current user."},
    {"name": "Home", "description": "Home dashboard of the current user."},
    {"name": "levels", "description": "Levels with their unlock status."},
    {"name": "topics", "description": "Topics of a level with the progress of the current user."},
    {"name": "lessons", "description": "Lessons and their rounds."},
    {"name": "rounds", "description": "Round questions, vocabulary actions and submissions."},
    {"name": "questions", "description": "Answer check for a single question."},
    {"name": "flashcards", "description": "Saved words, spaced repetition reviews and memory state."},
    {"name": "vocabulary", "description": "Vocabulary list and Vocabulary Quiz."},
    {"name": "grammar", "description": "Grammar lessons, practice and Grammar Quiz."},
    {"name": "Progress", "description": "Learning statistics of the current user."},
    {"name": "notifications", "description": "Notification settings and device tokens."},
]

app = FastAPI(
    title=settings.APP_NAME,
    version=APP_VERSION,
    description="Backend API for Owla English Learning App",
    openapi_tags=OPENAPI_TAGS,
)

media_root = Path(__file__).resolve().parent / "static" / "media"
if media_root.is_dir():
    app.mount("/static/media", StaticFiles(directory=media_root), name="learning-media")

# Middleware added first runs innermost. From the outside in: request limit, request ID, body limit.
app.add_middleware(BodyLimitMiddleware)
# Đăng ký global error handlers TRƯỚC mọi router (contract 10.2)
register_handlers(app)
# Added last, so it wraps the request ID middleware. Media files use no database, and a slow
# download must not hold a slot that the API needs.
app.add_middleware(
    RequestLimitMiddleware,
    limit=settings.MAX_CONCURRENT_REQUESTS,
    exempt_prefixes=("/static/media/",),
)
from app.api import auth

app.include_router(auth.router, prefix="/api/v1")
from app.api import levels

app.include_router(levels.router, prefix="/api/v1")
from app.api import profile

app.include_router(profile.router, prefix="/api/v1")
from app.api import lessons, topics

app.include_router(topics.router, prefix="/api/v1")
app.include_router(lessons.router, prefix="/api/v1")
from app.api import home

app.include_router(home.router, prefix="/api/v1")

from app.api import (
    flashcards,
    grammar,
    notifications,
    progress,
    questions,
    rounds,
    vocabulary,
)

app.include_router(rounds.router, prefix="/api/v1")
app.include_router(questions.router, prefix="/api/v1")
app.include_router(flashcards.router, prefix="/api/v1")
app.include_router(vocabulary.router, prefix="/api/v1")
app.include_router(progress.router, prefix="/api/v1")
app.include_router(grammar.router, prefix="/api/v1")
app.include_router(notifications.router, prefix="/api/v1")


@app.get("/", include_in_schema=False)
def root():
    return {
        "message": "Owla English API"
    }


@app.get(
    "/health", response_model=ApiResponse[HealthDto], tags=["system"],
    summary="Check the service and database connection",
    responses={503: {"model": ApiResponse[None], "description": "Database unavailable (internal-error)"}},
)
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return ok(
            {"service": "english-learning-api", "version": APP_VERSION, "database": "up"},
            message="OK",
        )

    except Exception:  # noqa: BLE001
        raise HTTPException(
            status_code=503,
            detail="Service Unavailable",
        )
