"""Fixed-batch, read-only Vocabulary and Grammar aggregates for one user."""
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, case, func, select
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

from app.models.grammar import GrammarLesson
from app.models.progress import UserVocabularyProgress
from app.models.quiz import QuizAttempt
from app.models.topic import Topic
from app.repositories.vocabulary_repository import due_flashcard_predicate


class LearningStatisticsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def vocabulary_counts(self, user_id: UUID, cutoff: datetime) -> dict[str, int]:
        progress = UserVocabularyProgress
        row = self.db.execute(select(
            func.count().filter(progress.status != "new").label("learned"),
            func.count().filter(progress.is_in_flashcard.is_(True)).label("in_flashcard"),
            func.count().filter(progress.status == "learning").label("learning"),
            func.count().filter(progress.status == "review").label("review"),
            func.count().filter(progress.status == "mastered").label("mastered"),
            func.count().filter(progress.status == "skipped").label("skipped"),
            func.count().filter(due_flashcard_predicate(user_id, cutoff)).label("due_today"),
        ).select_from(progress).where(progress.user_id == user_id)).one()
        return {key: int(value) for key, value in row._mapping.items()}

    def grammar_totals(self, user_id: UUID) -> tuple[int, int, Decimal | None]:
        best = select(
            QuizAttempt.grammar_lesson_id,
            func.max(QuizAttempt.score_percent).label("best_score"),
        ).where(
            QuizAttempt.user_id == user_id,
            QuizAttempt.kind == "grammar_quiz",
            QuizAttempt.grammar_lesson_id.is_not(None),
        ).group_by(QuizAttempt.grammar_lesson_id).subquery()
        total = select(func.count()).select_from(GrammarLesson).scalar_subquery()
        row = self.db.execute(select(
            total.label("lessons_total"),
            func.count().label("lessons_attempted"),
            func.avg(best.c.best_score).label("average_best_score_percent"),
        ).select_from(best)).one()
        return row.lessons_total, row.lessons_attempted, row.average_best_score_percent

    def recent_quizzes(self, user_id: UUID) -> list[RowMapping]:
        """Keep each attempt, even a legacy missing owner; the service validates its title."""
        title = case(
            (QuizAttempt.kind == "vocabulary_quiz", Topic.name),
            (QuizAttempt.kind == "grammar_quiz", GrammarLesson.title),
        ).label("title")
        statement = select(
            QuizAttempt.id, QuizAttempt.kind, title, QuizAttempt.score_percent,
            QuizAttempt.correct_count, QuizAttempt.total_questions, QuizAttempt.completed_at,
        ).select_from(QuizAttempt).outerjoin(Topic, and_(
            QuizAttempt.kind == "vocabulary_quiz", QuizAttempt.topic_id == Topic.id,
        )).outerjoin(GrammarLesson, and_(
            QuizAttempt.kind == "grammar_quiz", QuizAttempt.grammar_lesson_id == GrammarLesson.id,
        )).where(
            QuizAttempt.user_id == user_id,
            QuizAttempt.kind.in_(("vocabulary_quiz", "grammar_quiz")),
        ).order_by(QuizAttempt.completed_at.desc(), QuizAttempt.id.desc()).limit(10)
        return list(self.db.execute(statement).mappings())
