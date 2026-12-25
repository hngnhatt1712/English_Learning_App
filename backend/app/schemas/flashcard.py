"""Flashcard library and review schemas."""
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field

from app.core.schemas import CamelModel
from app.schemas.streak import StreakDto
from app.schemas.types import UtcDatetime
from app.schemas.vocabulary import (
    PartOfSpeech,
    SrsRating,
    VocabularyDto,
    VocabularyStatus,
)

FlashcardLibrarySort = Literal["-addedAt", "addedAt", "word"]
MemoryLevel = Literal["not_reviewed", "forgetting", "fair", "strong"]


class IntervalPreviewDto(CamelModel):
    """Days until the next review for each rating; 0 means the card stays due today."""

    again: int
    hard: int
    good: int
    easy: int


class MemoryStateDto(CamelModel):
    """Rounded for display: a stability of 0.001 day is shown as 0.0."""

    stability: float
    difficulty: float
    retrievability: float


class FlashcardLibraryItemDto(CamelModel):
    id: UUID
    topic_id: UUID
    topic_name: str
    word: str
    meaning: str
    part_of_speech: PartOfSpeech
    phonetic: str
    example: str | None
    image_url: str | None
    audio_url: str
    added_at: UtcDatetime | None
    status: VocabularyStatus
    next_review_at: UtcDatetime | None
    interval_days: int | None = Field(
        description="Days between the last review and the next one; 0 right after an FSRS again, null if never reviewed.",
    )
    retrievability: float | None
    memory_level: MemoryLevel | None


class FlashcardDto(CamelModel):
    vocabulary: VocabularyDto
    repetition_count: int
    interval_days: int
    ease_factor: float
    last_reviewed_at: UtcDatetime | None
    next_review_at: UtcDatetime
    retrievability: float | None
    memory_level: MemoryLevel | None
    interval_preview: IntervalPreviewDto | None


class FlashcardReviewRequest(CamelModel):
    model_config = ConfigDict(extra="forbid", validate_by_name=False)

    vocabulary_id: UUID
    rating: SrsRating


class FlashcardReviewResultDto(CamelModel):
    vocabulary_id: UUID
    status: VocabularyStatus
    repetition_count: int
    interval_days: int
    ease_factor: float
    next_review_at: UtcDatetime
    streak: StreakDto
    memory: MemoryStateDto | None
    memory_level: MemoryLevel | None


class MemoryCurvePointDto(CamelModel):
    day: int
    retrievability: float


class ReviewHistoryItemDto(CamelModel):
    reviewed_at: UtcDatetime
    rating: SrsRating
    elapsed_days: int | None
    predicted_retrievability: float | None
    interval_days: int


class FlashcardMemoryDto(CamelModel):
    vocabulary_id: UUID
    word: str
    meaning: str
    target_retention: float
    memory: MemoryStateDto | None
    memory_level: MemoryLevel | None
    last_reviewed_at: UtcDatetime | None
    next_review_at: UtcDatetime | None
    elapsed_days: int | None
    interval_days: int | None
    curve: list[MemoryCurvePointDto]
    history: list[ReviewHistoryItemDto]


class SimulationReviewRequest(CamelModel):
    model_config = ConfigDict(extra="forbid", validate_by_name=False)

    # Strict: "2", 2.5 and true are mistakes, not days.
    day: int = Field(
        strict=True, ge=0, le=365,
        description="Days since the first review. The first one must be 0; later ones may repeat but not decrease.",
    )
    rating: SrsRating


class MemorySimulationRequest(CamelModel):
    model_config = ConfigDict(extra="forbid", validate_by_name=False)

    target_retention: float = Field(
        strict=True, ge=0.8, le=0.95, allow_inf_nan=False,
        description="Recall wanted on the next review day. It changes only the FSRS intervals.",
    )
    reviews: list[SimulationReviewRequest] = Field(min_length=1, max_length=20)


class FsrsSimulatedReviewDto(CamelModel):
    day: int
    rating: SrsRating
    predicted_retrievability: float | None = Field(description="Recall just before this review; null for the first one.")
    stability: float
    difficulty: float
    interval_days: int
    next_review_day: int


class SimulationSegmentDto(CamelModel):
    """The forgetting curve between two reviews on different days, or after the last review."""

    start_day: int
    end_day: int
    points: list[MemoryCurvePointDto] = Field(description="At most 31 points; day counts from the first review.")


class FsrsSimulationDto(CamelModel):
    reviews: list[FsrsSimulatedReviewDto]
    segments: list[SimulationSegmentDto]


class Sm2SimulatedReviewDto(CamelModel):
    """The last three fields are null together once the SM-2 schedule is too far away to be a date."""

    day: int
    rating: SrsRating
    ease_factor: float | None
    interval_days: int | None
    next_review_day: int | None


class Sm2SimulationDto(CamelModel):
    reviews: list[Sm2SimulatedReviewDto]


class MemorySimulationDto(CamelModel):
    target_retention: float
    fsrs: FsrsSimulationDto
    sm2: Sm2SimulationDto
