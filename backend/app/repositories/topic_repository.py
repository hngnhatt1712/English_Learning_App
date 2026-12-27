"""Retrieve topics and store user-owned topic progress."""
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.activity import Activity
from app.models.lesson import Lesson
from app.models.progress import UserRoundProgress, UserTopicProgress
from app.models.topic import Topic


@dataclass(frozen=True)
class LevelTopicProgress:
    """Grouped topic progress for one user in one level."""

    topics_with_progress: int
    topics_completed: int
    stars: int


class TopicRepository:
    """Query topic content and progress without computing access states."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, topic_id: uuid.UUID) -> Topic | None:
        """Return the topic with this ID, or None when it does not exist."""
        stmt = select(Topic).where(Topic.id == topic_id)
        return self.db.scalars(stmt).one_or_none()

    def get_by_level_id(self, level_id: uuid.UUID) -> list[Topic]:
        """Return all topics in a level in deterministic content order."""
        stmt = (
            select(Topic)
            .where(Topic.level_id == level_id)
            .order_by(Topic.order_index.asc(), Topic.id.asc())
        )
        return list(self.db.scalars(stmt).all())

    def get_by_level_ids(self, level_ids: Sequence[uuid.UUID]) -> list[Topic]:
        """Fetch Topic content for multiple levels in a single query."""
        if not level_ids:
            return []
        return list(self.db.scalars(select(Topic).where(Topic.level_id.in_(level_ids))))

    def get_progress_by_topic_ids(
        self,
        user_id: uuid.UUID,
        topic_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, UserTopicProgress]:
        """Retrieve one user's progress in one batch, skipping empty input."""
        if not topic_ids:
            return {}
        stmt = select(UserTopicProgress).where(
            UserTopicProgress.user_id == user_id,
            UserTopicProgress.topic_id.in_(topic_ids),
        )
        return {progress.topic_id: progress for progress in self.db.scalars(stmt).all()}

    def round_totals(self, user_id: uuid.UUID, topic_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
        stmt = self._round_totals_query(user_id).where(Lesson.topic_id.in_(topic_ids))
        return {topic_id: (completed, stars) for topic_id, completed, stars in self.db.execute(stmt)}

    def _round_totals_query(self, user_id: uuid.UUID):
        return (
            select(Lesson.topic_id.label("topic_id"),
                   func.count().filter(UserRoundProgress.status == "completed").label("completed"),
                   func.sum(UserRoundProgress.stars).label("stars"))
            .select_from(UserRoundProgress)
            .join(Activity, Activity.id == UserRoundProgress.round_id)
            .join(Lesson, Lesson.id == Activity.lesson_id)
            .where(UserRoundProgress.user_id == user_id)
            .group_by(Lesson.topic_id)
        )

    def get_counts_by_level(self) -> dict[uuid.UUID, int]:
        """Count content topics for all levels in one grouped query."""
        stmt = select(Topic.level_id, func.count(Topic.id)).group_by(Topic.level_id)
        return {level_id: int(count) for level_id, count in self.db.execute(stmt)}

    def complete(self, user_id: uuid.UUID, topic_id: uuid.UUID) -> bool:
        """Record completion and the current best Round star total under the submitter's lock."""
        row = self.db.get(UserTopicProgress, (user_id, topic_id))
        newly_completed = row is None or row.status != "completed"
        if row is None:
            row = UserTopicProgress(user_id=user_id, topic_id=topic_id, status="completed", stars=0)
            self.db.add(row)
        row.status = "completed"
        row.stars = self.round_totals(user_id, [topic_id]).get(topic_id, (0, 0))[1]
        return newly_completed

    def get_progress_totals_by_level(self, user_id: uuid.UUID) -> dict[uuid.UUID, LevelTopicProgress]:
        """Sum Round records once per Topic, with the same legacy fallback as TopicDto."""
        rounds = self._round_totals_query(user_id).subquery()
        stmt = (
            select(
                Topic.level_id,
                func.count(UserTopicProgress.topic_id),
                func.coalesce(func.sum(case((UserTopicProgress.status == "completed", 1), else_=0)), 0),
                func.coalesce(func.sum(func.coalesce(rounds.c.stars, UserTopicProgress.stars, 0)), 0),
            )
            .outerjoin(UserTopicProgress, (UserTopicProgress.topic_id == Topic.id)
                       & (UserTopicProgress.user_id == user_id))
            .outerjoin(rounds, rounds.c.topic_id == Topic.id)
            .group_by(Topic.level_id)
        )
        return {
            level_id: LevelTopicProgress(int(count), int(completed or 0), int(stars or 0))
            for level_id, count, completed, stars in self.db.execute(stmt)
        }
