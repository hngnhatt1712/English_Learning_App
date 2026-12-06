"""Progress response shapes from contract sections 6.11 and 7.9."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.core.schemas import CamelModel
from app.schemas.enums import ContentStatus


class ProgressTopicDto(CamelModel):
    topic_id: UUID
    name: str
    status: ContentStatus
    stars: int = Field(ge=0)
    max_stars: int = Field(ge=0)
    rounds_completed: int = Field(ge=0)
    rounds_total: int = Field(ge=0)


class ProgressLevelDto(CamelModel):
    level_id: UUID
    name: str
    status: ContentStatus
    stars: int = Field(ge=0)
    max_stars: int = Field(ge=0)
    progress_percent: float = Field(ge=0, le=100)
    topics_completed: int = Field(ge=0)
    topics_total: int = Field(ge=0)
    rounds_completed: int = Field(ge=0)
    rounds_total: int = Field(ge=0)
    topics: list[ProgressTopicDto]


class VocabularyStatsDto(CamelModel):
    learned: int = Field(ge=0)
    in_flashcard: int = Field(ge=0)
    learning: int = Field(ge=0)
    review: int = Field(ge=0)
    mastered: int = Field(ge=0)
    skipped: int = Field(ge=0)
    due_today: int = Field(ge=0)


class GrammarStatsDto(CamelModel):
    lessons_total: int = Field(ge=0)
    lessons_attempted: int = Field(ge=0)
    average_best_score_percent: float | None = Field(ge=0, le=100)


class QuizSummaryDto(CamelModel):
    id: UUID
    kind: Literal["vocabulary_quiz", "grammar_quiz"]
    title: str
    score_percent: float = Field(ge=0, le=100)
    correct_count: int = Field(ge=0)
    total_questions: int = Field(ge=0)
    completed_at: datetime


class ProgressDto(CamelModel):
    total_stars: int = Field(ge=0)
    max_stars: int = Field(ge=0)
    levels: list[ProgressLevelDto]
    vocabulary: VocabularyStatsDto
    grammar: GrammarStatsDto
    recent_quizzes: list[QuizSummaryDto] = Field(max_length=10)
