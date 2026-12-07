"""Read Grammar content and user-scoped quiz aggregates in fixed batches."""
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.grammar import GrammarLesson
from app.models.level import Level
from app.models.question import Question
from app.models.quiz import QuizAttempt


class GrammarRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, lesson_id: UUID) -> GrammarLesson | None:
        return self.db.scalar(select(GrammarLesson).where(GrammarLesson.id == lesson_id))

    def list_lessons(self, level_ids: list[UUID], page: int, limit: int) -> tuple[list[GrammarLesson], int]:
        if not level_ids:
            return [], 0
        allowed = GrammarLesson.level_id.in_(level_ids)
        total = self.db.scalar(select(func.count()).select_from(GrammarLesson).where(allowed)) or 0
        lessons = self.db.scalars(
            select(GrammarLesson)
            .join(Level, GrammarLesson.level_id == Level.id)
            .where(allowed)
            .order_by(Level.order_index, Level.id, GrammarLesson.order_index, GrammarLesson.id)
            .offset((page - 1) * limit).limit(limit)
        ).all()
        return list(lessons), total

    def best_scores(self, user_id: UUID, lesson_ids: list[UUID]) -> dict[UUID, Decimal]:
        if not lesson_ids:
            return {}
        rows = self.db.execute(
            select(QuizAttempt.grammar_lesson_id, func.max(QuizAttempt.score_percent))
            .where(
                QuizAttempt.user_id == user_id,
                QuizAttempt.kind == "grammar_quiz",
                QuizAttempt.grammar_lesson_id.in_(lesson_ids),
            )
            .group_by(QuizAttempt.grammar_lesson_id)
        )
        return {lesson_id: score for lesson_id, score in rows if lesson_id is not None}

    def question_counts(self, lesson_id: UUID) -> dict[str, int]:
        rows = self.db.execute(
            select(Question.purpose, func.count())
            .where(
                Question.grammar_lesson_id == lesson_id,
                Question.source == "grammar",
                Question.purpose.in_(("practice", "quiz")),
            )
            .group_by(Question.purpose)
        )
        return {purpose: count for purpose, count in rows if purpose is not None}

    def get_questions(self, lesson_id: UUID, purpose: str) -> list[Question]:
        """Read the entire fixed set, including invalid rows for service validation."""
        return list(self.db.scalars(
            select(Question)
            .where(
                Question.grammar_lesson_id == lesson_id,
                Question.source == "grammar",
                Question.purpose == purpose,
            )
            .order_by(Question.id)
        ))
