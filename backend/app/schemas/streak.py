"""Shared Streak response shape from contract section 6.9."""
from datetime import date

from pydantic import Field

from app.core.schemas import CamelModel


class StreakDto(CamelModel):
    current: int = Field(ge=0)
    last_learning_date: date | None
    learned_today: bool
