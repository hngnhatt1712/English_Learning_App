"""Reusable learning statistics; callers may share one aware cutoff with Home/review."""
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.repositories.learning_statistics_repository import LearningStatisticsRepository
from app.schemas.progress import GrammarStatsDto, QuizSummaryDto, VocabularyStatsDto
from app.services.round_content import content_error


def get_vocabulary_statistics(db: Session, user_id: UUID, *, now: datetime | None = None) -> VocabularyStatsDto:
    cutoff = now if now is not None else datetime.now(UTC)
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("Vocabulary statistics require an aware cutoff")
    return VocabularyStatsDto.model_validate(LearningStatisticsRepository(db).vocabulary_counts(user_id, cutoff))


def get_grammar_statistics(db: Session, user_id: UUID) -> GrammarStatsDto:
    total, attempted, average = LearningStatisticsRepository(db).grammar_totals(user_id)
    return GrammarStatsDto(
        lessons_total=total, lessons_attempted=attempted,
        average_best_score_percent=(float(average.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
                                    if average is not None else None),
    )


def get_recent_quizzes(db: Session, user_id: UUID) -> list[QuizSummaryDto]:
    try:
        summaries = []
        for row in LearningStatisticsRepository(db).recent_quizzes(user_id):
            summary = QuizSummaryDto.model_validate(row)
            timestamp = summary.completed_at
            if not summary.title.strip() or timestamp.tzinfo is None or timestamp.utcoffset() is None:
                raise ValueError("Quiz history content is unavailable")
            # PostgreSQL session timezone may differ from UTC. Preserve microseconds.
            summaries.append(summary.model_copy(update={"completed_at": timestamp.astimezone(UTC)}))
        return summaries
    except (ValueError, ValidationError):
        raise content_error() from None
