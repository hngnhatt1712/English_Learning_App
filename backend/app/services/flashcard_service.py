"""Read saved flashcards and record ratings for the authenticated user."""
from datetime import datetime, timezone
from uuid import UUID

from app.core.config import settings
from app.core.errors import AppError, ErrorType
from app.models.progress import UserVocabularyProgress
from app.models.review_log import ReviewLog
from app.models.user import User
from app.repositories.review_log_repository import ReviewLogRepository
from app.repositories.topic_repository import TopicRepository
from app.repositories.vocabulary_repository import VocabularyRepository
from app.schemas.flashcard import (
    FlashcardDto,
    FlashcardLibraryItemDto,
    FlashcardLibrarySort,
    FlashcardMemoryDto,
    FlashcardReviewRequest,
    FlashcardReviewResultDto,
    FsrsSimulatedReviewDto,
    FsrsSimulationDto,
    MemoryCurvePointDto,
    MemorySimulationDto,
    MemorySimulationRequest,
    SimulationReviewRequest,
    SimulationSegmentDto,
    Sm2SimulatedReviewDto,
    Sm2SimulationDto,
)
from app.services import fsrs_core, streak_service
from app.services.flashcard_memory import (
    elapsed_days,
    forgetting_curve,
    rated_card_memory,
    read_card_memory,
    review_history,
    round_recall,
)
from app.services.memory_simulation_service import RatedDay, simulate
from app.services.review_scheduler import CardState, ReviewPlan, plan_review
from app.services.round_content import content_error, vocabulary_dto
from app.services.spaced_repetition_service import SrsStateError


def list_flashcard_library(
    repository: VocabularyRepository, user_id: UUID, *, topic_id: UUID | None,
    search: str | None, sort: FlashcardLibrarySort | None, page: int, limit: int,
) -> tuple[list[FlashcardLibraryItemDto], int]:
    if topic_id is not None and TopicRepository(repository.db).get_by_id(topic_id) is None:
        raise AppError(404, ErrorType.NOT_FOUND, "Topic not found")
    cards, total = repository.list_flashcard_library(
        user_id, topic_id=topic_id, search=(search or "").strip(),
        sort=sort, offset=(page - 1) * limit, limit=limit,
    )
    now, algorithm = datetime.now(timezone.utc), settings.SRS_ALGORITHM  # Read once for the whole page.
    items = []
    for word, progress, topic_name in cards:
        vocabulary = vocabulary_dto(word, progress)
        memory = read_card_memory(progress, now, algorithm)
        items.append(FlashcardLibraryItemDto(
            id=vocabulary.id,
            topic_id=vocabulary.topic_id,
            topic_name=topic_name,
            word=vocabulary.word,
            meaning=vocabulary.meaning,
            part_of_speech=vocabulary.part_of_speech,
            phonetic=vocabulary.phonetic,
            example=vocabulary.example,
            image_url=vocabulary.image_url,
            audio_url=vocabulary.audio_url,
            added_at=progress.added_to_flashcard_at,
            status=vocabulary.status,
            next_review_at=progress.next_review,
            interval_days=None if progress.last_reviewed is None else progress.interval,
            retrievability=memory.retrievability,
            memory_level=memory.memory_level,
        ))
    return items, total


def list_due_flashcards(
    repository: VocabularyRepository, user_id: UUID, *, page: int, limit: int,
) -> tuple[list[FlashcardDto], int]:
    now, algorithm = datetime.now(timezone.utc), settings.SRS_ALGORITHM  # Read once for the whole page.
    cards, total = repository.list_due_flashcards(
        user_id, now, offset=(page - 1) * limit, limit=limit,
    )
    items = []
    for word, progress in cards:
        next_review = progress.next_review
        if next_review is None:
            raise content_error()
        memory = read_card_memory(progress, now, algorithm)
        items.append(FlashcardDto(
            vocabulary=vocabulary_dto(word, progress),
            repetition_count=progress.repetition_count,
            interval_days=progress.interval,
            ease_factor=float(progress.ease_factor),
            last_reviewed_at=progress.last_reviewed,
            next_review_at=next_review,
            retrievability=memory.retrievability,
            memory_level=memory.memory_level,
            interval_preview=memory.interval_preview,
        ))
    return items, total


def get_flashcard_memory(repository: VocabularyRepository, user_id: UUID, vocabulary_id: UUID) -> FlashcardMemoryDto:
    now, algorithm = datetime.now(timezone.utc), settings.SRS_ALGORITHM
    found = repository.get_flashcard(user_id, vocabulary_id)
    if found is None:
        raise AppError(404, ErrorType.NOT_FOUND, "Flashcard not found")
    word, card = found
    card_memory = read_card_memory(card, now, algorithm)
    reviewed_at = card.last_reviewed
    elapsed, curve, history = None, [], []
    if reviewed_at is not None:
        elapsed = elapsed_days(reviewed_at, now)
        if card_memory.state is not None:
            curve = forgetting_curve(card_memory.state, card.interval, elapsed)
        # A rating saved since the card was read must not show up next to its older state.
        history = review_history(ReviewLogRepository(repository.db).list_recent(
            user_id, vocabulary_id, reviewed_until=reviewed_at,
        ))
    return FlashcardMemoryDto(
        vocabulary_id=word.id,
        word=word.word,
        meaning=word.meaning,
        target_retention=fsrs_core.DEFAULT_TARGET_RETENTION,
        memory=card_memory.memory,
        memory_level=card_memory.memory_level,
        last_reviewed_at=reviewed_at,
        next_review_at=card.next_review,
        elapsed_days=elapsed,
        interval_days=None if reviewed_at is None else card.interval,
        curve=curve,
        history=history,
    )


def simulate_flashcard_memory(body: MemorySimulationRequest) -> MemorySimulationDto:
    """Answer from the request alone: no session, no user data and no SRS_ALGORITHM."""
    _check_review_days(body.reviews)
    result = simulate([RatedDay(item.day, item.rating) for item in body.reviews], body.target_retention)
    return MemorySimulationDto(
        target_retention=body.target_retention,
        fsrs=FsrsSimulationDto(
            reviews=[FsrsSimulatedReviewDto(
                day=step.day, rating=step.rating,
                predicted_retrievability=None if step.predicted_r is None else round_recall(step.predicted_r),
                stability=round(step.stability, 2), difficulty=round(step.difficulty, 2),
                interval_days=step.interval_days, next_review_day=step.day + step.interval_days,
            ) for step in result.fsrs],
            segments=[SimulationSegmentDto(
                start_day=segment.start_day, end_day=segment.end_day,
                points=[MemoryCurvePointDto(day=day, retrievability=round_recall(recall))
                        for day, recall in segment.points],
            ) for segment in result.segments],
        ),
        sm2=Sm2SimulationDto(reviews=[Sm2SimulatedReviewDto(
            day=step.day, rating=step.rating,
            ease_factor=None if step.ease_factor is None else float(step.ease_factor),
            interval_days=step.interval_days,
            next_review_day=None if step.interval_days is None else step.day + step.interval_days,
        ) for step in result.sm2]),
    )


def rate_flashcard(
    repository: VocabularyRepository, user: User, body: FlashcardReviewRequest,
) -> FlashcardReviewResultDto:
    algorithm = settings.SRS_ALGORITHM  # One read, so card and log always agree.
    # Authentication already opened this request's transaction.
    try:
        card = repository.lock_flashcard_for_review(user, body.vocabulary_id)
        if card is None:
            raise AppError(404, ErrorType.NOT_FOUND, "Flashcard not found")

        now = datetime.now(timezone.utc)
        try:
            plan = plan_review(CardState.from_progress(card), body.rating, now, algorithm)
        except SrsStateError:
            raise content_error() from None
        _apply_plan(card, plan)
        ReviewLogRepository(repository.db).add(_review_log(user.id, card.vocabulary_id, plan))
        streak = streak_service.touch(user, today=streak_service.today_vn(now))
        memory = rated_card_memory(plan)
        result = FlashcardReviewResultDto(
            vocabulary_id=card.vocabulary_id, status=plan.status, repetition_count=plan.repetition_count,
            interval_days=plan.interval_days, ease_factor=float(plan.ease_factor), next_review_at=plan.next_review_at,
            streak=streak, memory=memory.memory, memory_level=memory.memory_level,
        )
        repository.db.commit()
        return result
    except Exception:
        repository.db.rollback()
        raise


def _check_review_days(reviews: list[SimulationReviewRequest]) -> None:
    previous = 0
    for index, item in enumerate(reviews):
        if item.day < previous or (index == 0 and item.day != 0):
            message = "Day must not be before the previous review" if index else "The first review must be on day 0"
            raise AppError(422, ErrorType.VALIDATION_ERROR, "One or more fields failed validation", errors=[
                {"field": f"reviews.{index}.day", "message": message, "code": "INVALID_VALUE"},
            ])
        previous = item.day


def _apply_plan(card: UserVocabularyProgress, plan: ReviewPlan) -> None:
    card.status = plan.status
    card.repetition_count = plan.repetition_count
    card.interval = plan.interval_days
    card.ease_factor = plan.ease_factor
    card.next_review = plan.next_review_at
    card.last_reviewed = plan.last_reviewed_at
    card.stability = plan.stability
    card.difficulty = plan.difficulty


def _review_log(user_id: UUID, vocabulary_id: UUID, plan: ReviewPlan) -> ReviewLog:
    return ReviewLog(
        user_id=user_id, vocabulary_id=vocabulary_id, rating=int(plan.rating),
        reviewed_at=plan.last_reviewed_at, elapsed_days=plan.elapsed_days,
        stability_before=plan.stability_before, difficulty_before=plan.difficulty_before,
        predicted_r=plan.predicted_r, stability_after=plan.stability, difficulty_after=plan.difficulty,
        interval_after=plan.interval_days, algorithm=plan.algorithm, params_version=plan.params_version,
    )
