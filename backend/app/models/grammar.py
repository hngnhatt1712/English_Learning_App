"""Grammar content shared by Practice questions and Quiz history."""
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.level import Level
    from app.models.question import Question
    from app.models.quiz import QuizAttempt


class GrammarLesson(Base):
    __tablename__ = "grammar_lessons"
    __table_args__ = (Index("ix_grammar_lessons_level_id_order_index", "level_id", "order_index"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    level_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("levels.id", ondelete="RESTRICT", name="fk_grammar_lessons_level_id_levels"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    example: Mapped[str] = mapped_column(Text, nullable=False)
    # Seed ordering is not yet finalized; do not impose uniqueness or a default.
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)

    level: Mapped["Level"] = relationship(back_populates="grammar_lessons")
    questions: Mapped[list["Question"]] = relationship(
        back_populates="grammar_lesson", passive_deletes="all",
    )
    quiz_attempts: Mapped[list["QuizAttempt"]] = relationship(
        back_populates="grammar_lesson", passive_deletes="all",
    )
