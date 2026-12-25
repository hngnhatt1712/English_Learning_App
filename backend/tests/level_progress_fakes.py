"""Snapshot fixtures for legacy service tests with three topics per fake Level."""
from app.models.user import User
from app.repositories.level_repository import LevelRepository
from app.services.level_progress_provider import UserLevelProgress, build_level_progress
from sqlalchemy.orm import Session


def no_progress_snapshot(
    db: Session, user: User, *, level_repo: LevelRepository,
) -> UserLevelProgress:
    """Keep legacy fixtures DB-free while exercising real snapshot construction."""
    levels = level_repo.get_all()
    return build_level_progress(
        user.id, user.selected_level_id, levels, {level.id: 3 for level in levels}, {}
    )
