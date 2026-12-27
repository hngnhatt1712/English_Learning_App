"""Read Grammar content using the existing D22 Level access snapshot."""
import random
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorType
from app.models.grammar import GrammarLesson
from app.models.user import User
from app.repositories.grammar_repository import GrammarRepository
from app.schemas.grammar import (
    GrammarLessonDetailDto,
    GrammarLessonSummaryDto,
    GrammarMode,
    GrammarQuizDto,
)
from app.services.level_progress_provider import (
    UserLevelProgress,
    get_user_level_progress,
)
from app.services.round_content import content_error, question_dto, stored_payload

GRAMMAR_QUESTION_TYPES = frozenset({"multiple_choice", "sentence_correction", "sentence_completion", "fill_blank"})


def _require_level(snapshot: UserLevelProgress, level_id: UUID) -> None:
    if level_id not in snapshot.statuses:
        raise AppError(404, ErrorType.NOT_FOUND, "Level not found")
    if not snapshot.is_unlocked(level_id):
        raise AppError(403, ErrorType.LEVEL_LOCKED, "Level is locked")


def require_grammar_lesson(db: Session, user: User, lesson_id: UUID) -> GrammarLesson:
    """Resolve the content owner and require D22 access before reading questions."""
    lesson = GrammarRepository(db).get_by_id(lesson_id)
    if lesson is None:
        raise AppError(404, ErrorType.NOT_FOUND, "Grammar lesson not found")
    snapshot = get_user_level_progress(db, user)
    _require_level(snapshot, lesson.level_id)
    return lesson


def list_lessons(
    db: Session, user: User, *, level_id: UUID | None = None, page: int = 1, limit: int = 20,
) -> tuple[list[GrammarLessonSummaryDto], int]:
    snapshot = get_user_level_progress(db, user)
    if level_id is not None:
        _require_level(snapshot, level_id)
        level_ids = [level_id]
    else:
        level_ids = [level.id for level in snapshot.levels if snapshot.is_unlocked(level.id)]
    repo = GrammarRepository(db)
    lessons, total = repo.list_lessons(level_ids, page, limit)
    best = repo.best_scores(user.id, [lesson.id for lesson in lessons])
    return [
        GrammarLessonSummaryDto(
            id=lesson.id, level_id=lesson.level_id, title=lesson.title, order_index=lesson.order_index,
            best_score_percent=float(best[lesson.id]) if lesson.id in best else None,
        )
        for lesson in lessons
    ], total


def get_lesson_detail(db: Session, user: User, lesson_id: UUID) -> GrammarLessonDetailDto:
    repo = GrammarRepository(db)
    lesson = require_grammar_lesson(db, user, lesson_id)
    counts = repo.question_counts(lesson.id)
    best = repo.best_scores(user.id, [lesson.id])
    return GrammarLessonDetailDto(
        id=lesson.id, level_id=lesson.level_id, title=lesson.title,
        explanation=lesson.explanation, example=lesson.example,
        # These are actual counts, not a policy for reading/submitting empty quizzes (O14).
        practice_question_count=counts.get("practice", 0), quiz_question_count=counts.get("quiz", 0),
        best_score_percent=float(best[lesson.id]) if lesson.id in best else None,
    )


def get_lesson_quiz(db: Session, user: User, lesson_id: UUID, mode: GrammarMode = "quiz") -> GrammarQuizDto:
    lesson = require_grammar_lesson(db, user, lesson_id)
    questions = GrammarRepository(db).get_questions(lesson.id, mode)
    if any(question.type not in GRAMMAR_QUESTION_TYPES for question in questions):
        raise content_error()
    # Validate every row: dropping one would silently change the D21 set/count.
    payloads = {question.id: stored_payload(question) for question in questions}
    random.shuffle(questions)  # Only the local list changes, never persisted IDs/payloads.
    public = [question_dto(question, payloads[question.id], order, {})
              for order, question in enumerate(questions, 1)]
    return GrammarQuizDto(grammar_lesson_id=lesson.id, mode=mode, total_questions=len(public), questions=public)
