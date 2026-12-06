"""Home orchestration using one user-owned Level snapshot and aware cutoff."""
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorType
from app.models.user import User
from app.repositories.lesson_repository import LessonRepository
from app.repositories.round_repository import RoundRepository
from app.schemas.enums import ContentStatus
from app.schemas.home import HomeCurrentTopicDto, HomeDto, HomeRoundDto
from app.schemas.profile import LevelBriefDto
from app.services import topic_service
from app.services.learning_statistics_service import get_vocabulary_statistics
from app.services.level_progress_provider import (
    UserLevelProgress,
    get_user_level_progress,
)
from app.services.streak_service import read_streak
from app.services.topic_service import TopicState

logger = logging.getLogger(__name__)


def compute_progress_percent(stars: int, max_stars: int) -> float:
    """Return a percentage rounded to one decimal, including empty content."""
    return round(stars / max_stars * 100, 1) if max_stars > 0 else 0.0


def select_current_topic(states: Sequence[TopicState]) -> TopicState | None:
    """Select the first effectively unlocked Topic without mutating input."""
    return min(
        (state for state in states if state.status == ContentStatus.UNLOCKED),
        key=lambda state: (state.topic.order_index, state.topic.id),
        default=None,
    )


def _selected_level(snapshot: UserLevelProgress) -> LevelBriefDto | None:
    if snapshot.selected_level_id is None:
        return None
    for level in snapshot.levels:
        if level.id == snapshot.selected_level_id:
            stats = snapshot.stats_by_level_id[level.id]
            return LevelBriefDto(
                id=level.id, name=level.name, stars=stats.stars, max_stars=stats.max_stars,
                progress_percent=compute_progress_percent(stats.stars, stats.max_stars),
            )
    raise AppError(404, ErrorType.NOT_FOUND, "Level not found")


class HomeService:
    def __init__(self, db: Session, lessons: LessonRepository, rounds: RoundRepository) -> None:
        self.db = db
        self.lessons = lessons
        self.rounds = rounds

    def _current_topic(self, state: TopicState, user_id: UUID) -> HomeCurrentTopicDto:
        lessons = self.lessons.get_by_topic_id(state.topic.id)
        if not lessons:
            logger.error("Home current Topic has no Lesson")
            raise AppError(500, ErrorType.INTERNAL_ERROR, "Learning content is unavailable")
        activity = self.rounds.first_incomplete(user_id, lessons[0].id)
        current_round = HomeRoundDto.model_validate({
            "id": activity.id, "round_number": activity.round_number, "type": activity.round_type,
        }) if activity is not None else None
        return HomeCurrentTopicDto(
            id=state.topic.id, name=state.topic.name, lesson_id=lessons[0].id,
            round=current_round,
            is_new=not self.rounds.has_started_topic(user_id, state.topic.id),
        )

    def get_home(self, user: User, *, now: datetime | None = None) -> HomeDto:
        """Build Home with one Level snapshot and fixed batches, independent of content count."""
        cutoff = now if now is not None else datetime.now(UTC)
        streak = read_streak(user, now=cutoff)
        snapshot = get_user_level_progress(self.db, user)
        vocabulary = get_vocabulary_statistics(self.db, user.id, now=cutoff)
        level = _selected_level(snapshot)
        current_topic = None
        if level is not None:
            states = topic_service.get_topic_states_for_level(self.db, user.id, level.id, snapshot=snapshot)
            selected = select_current_topic(states)
            if selected is not None:
                current_topic = self._current_topic(selected, user.id)
        return HomeDto(
            username=user.username, level=level, current_topic=current_topic,
            total_stars=sum(stats.stars for stats in snapshot.stats_by_level_id.values()),
            max_stars=sum(stats.max_stars for stats in snapshot.stats_by_level_id.values()),
            review_count=vocabulary.due_today, flashcard_count=vocabulary.in_flashcard,
            streak=streak,
        )


def get_home(db: Session, user: User, *, now: datetime | None = None) -> HomeDto:
    """Keep the session-based entry point for callers outside FastAPI."""
    return HomeService(db, LessonRepository(db), RoundRepository(db)).get_home(user, now=now)
