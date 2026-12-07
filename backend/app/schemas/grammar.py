"""Grammar lesson read DTOs (contract 7.8)."""
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.core.schemas import CamelModel
from app.schemas.question import AnswerBase, QuestionDto
from app.schemas.round import SubmitRoundAnswer

GrammarMode = Literal["practice", "quiz"]


class GrammarLessonSummaryDto(CamelModel):
    id: UUID
    level_id: UUID
    title: str
    order_index: int
    best_score_percent: float | None = Field(ge=0, le=100)


class GrammarLessonDetailDto(CamelModel):
    id: UUID
    level_id: UUID
    title: str
    explanation: str
    example: str
    practice_question_count: int = Field(ge=0)
    quiz_question_count: int = Field(ge=0)
    best_score_percent: float | None = Field(ge=0, le=100)


class GrammarQuizDto(CamelModel):
    grammar_lesson_id: UUID
    mode: GrammarMode
    total_questions: int = Field(ge=0)
    questions: list[QuestionDto]


class SubmitGrammarQuizRequest(AnswerBase):
    grammar_lesson_id: UUID
    # Required array; [] is valid. Vocabulary Quiz's 5–20 limit does not apply.
    answers: list[SubmitRoundAnswer]
