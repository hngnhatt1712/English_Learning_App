"""Sprint 7 Progress draft using the shared Level and Topic statistics."""
from collections import defaultdict
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.topic import Topic
from app.models.user import User
from app.repositories.topic_repository import TopicRepository
from app.schemas.progress import (
    GrammarStatsDto,
    ProgressDto,
    ProgressLevelDto,
    ProgressTopicDto,
    VocabularyStatsDto,
)
from app.services.home_service import compute_progress_percent
from app.services.level_progress_provider import get_user_level_progress
from app.services.topic_service import _topic_dto, compute_topic_states


class ProgressService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_progress(self, user: User) -> ProgressDto:
        snapshot = get_user_level_progress(self.db, user)
        repo = TopicRepository(self.db)
        topics = repo.get_by_level_ids([level.id for level in snapshot.levels])
        topic_ids = [topic.id for topic in topics]
        stored = repo.get_progress_by_topic_ids(user.id, topic_ids)
        totals = repo.round_totals(user.id, topic_ids)
        by_level: dict[UUID, list[Topic]] = defaultdict(list)
        for topic in topics:
            by_level[topic.level_id].append(topic)
        levels = []
        for level in snapshot.levels:
            states = compute_topic_states(by_level[level.id], stored, snapshot.is_unlocked(level.id))
            topic_dtos = [_topic_dto(state, totals.get(state.topic.id)) for state in states]
            stats = snapshot.stats_by_level_id[level.id]
            levels.append(ProgressLevelDto(
                level_id=level.id, name=level.name, status=snapshot.status_of(level.id),
                stars=stats.stars, max_stars=stats.max_stars,
                progress_percent=compute_progress_percent(stats.stars, stats.max_stars),
                topics_completed=stats.topics_completed, topics_total=stats.topics_total,
                rounds_completed=sum(topic.rounds_completed for topic in topic_dtos),
                rounds_total=sum(topic.rounds_total for topic in topic_dtos),
                topics=[ProgressTopicDto(
                    topic_id=topic.id, name=topic.name, status=topic.status, stars=topic.stars,
                    max_stars=topic.max_stars, rounds_completed=topic.rounds_completed, rounds_total=topic.rounds_total,
                ) for topic in topic_dtos],
            ))
        # Sprint 9 supplies the remaining statistics. Keep the complete contract shape now.
        return ProgressDto(
            total_stars=sum(level.stars for level in levels),
            max_stars=sum(level.max_stars for level in levels),
            levels=levels,
            vocabulary=VocabularyStatsDto(in_flashcard=0, learning=0, review=0, mastered=0, skipped=0, due_today=0),
            grammar=GrammarStatsDto(lessons_total=0, lessons_attempted=0, average_best_score_percent=None),
            recent_quizzes=[],
        )
