package com.nhom21.english_learning_app.data.remote.mapper

import com.nhom21.english_learning_app.data.remote.dto.FlashcardMemoryDto
import com.nhom21.english_learning_app.data.remote.dto.FsrsSimulatedReviewDto
import com.nhom21.english_learning_app.data.remote.dto.IntervalPreviewDto
import com.nhom21.english_learning_app.data.remote.dto.MemoryCurvePointDto
import com.nhom21.english_learning_app.data.remote.dto.MemoryLevelDto
import com.nhom21.english_learning_app.data.remote.dto.MemorySimulationDto
import com.nhom21.english_learning_app.data.remote.dto.MemorySimulationRequest
import com.nhom21.english_learning_app.data.remote.dto.MemoryStateDto
import com.nhom21.english_learning_app.data.remote.dto.ReviewHistoryItemDto
import com.nhom21.english_learning_app.data.remote.dto.ReviewedRatingDto
import com.nhom21.english_learning_app.data.remote.dto.SimulationReviewRequest
import com.nhom21.english_learning_app.data.remote.dto.SimulationSegmentDto
import com.nhom21.english_learning_app.data.remote.dto.Sm2SimulatedReviewDto
import com.nhom21.english_learning_app.data.remote.dto.SrsRatingDto
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.FsrsSimulatedReview
import com.nhom21.english_learning_app.domain.model.IntervalPreview
import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemorySimulation
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import com.nhom21.english_learning_app.domain.model.MemoryState
import com.nhom21.english_learning_app.domain.model.ReviewHistoryItem
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.SimulationSegment
import com.nhom21.english_learning_app.domain.model.Sm2SimulatedReview
import com.nhom21.english_learning_app.domain.model.WordMemory

// List order always comes from the server: never sort, filter or round these values here.

/** A value outside 0..1, or not finite, is treated as absent so that one bad value cannot fail a whole list. */
internal fun Double?.asProbability(): Double? = this?.takeIf { it in 0.0..1.0 }

internal fun MemoryLevelDto.toDomain() = when (this) {
    MemoryLevelDto.NOT_REVIEWED -> MemoryLevel.NOT_REVIEWED
    MemoryLevelDto.FORGETTING -> MemoryLevel.FORGETTING
    MemoryLevelDto.FAIR -> MemoryLevel.FAIR
    MemoryLevelDto.STRONG -> MemoryLevel.STRONG
    MemoryLevelDto.UNKNOWN -> MemoryLevel.UNKNOWN
}

internal fun ReviewedRatingDto.toDomain() = when (this) {
    ReviewedRatingDto.AGAIN -> ReviewedRating.AGAIN
    ReviewedRatingDto.HARD -> ReviewedRating.HARD
    ReviewedRatingDto.GOOD -> ReviewedRating.GOOD
    ReviewedRatingDto.EASY -> ReviewedRating.EASY
    ReviewedRatingDto.UNKNOWN -> ReviewedRating.UNKNOWN
}

internal fun FlashcardRating.toDto() = when (this) {
    FlashcardRating.AGAIN -> SrsRatingDto.AGAIN
    FlashcardRating.HARD -> SrsRatingDto.HARD
    FlashcardRating.GOOD -> SrsRatingDto.GOOD
    FlashcardRating.EASY -> SrsRatingDto.EASY
}

internal fun IntervalPreviewDto.toDomain() = IntervalPreview(again = again, hard = hard, good = good, easy = easy)

internal fun MemoryStateDto.toDomain() = MemoryState(
    stability = stability,
    difficulty = difficulty,
    retrievability = retrievability.asProbability(),
)

internal fun MemoryCurvePointDto.toDomain() = MemoryCurvePoint(day, retrievability.asProbability())

internal fun FlashcardMemoryDto.toDomain() = WordMemory(
    vocabularyId = vocabularyId,
    word = word,
    meaning = meaning,
    targetRetention = targetRetention,
    memory = memory?.toDomain(),
    memoryLevel = memoryLevel?.toDomain(),
    lastReviewedAt = lastReviewedAt,
    nextReviewAt = nextReviewAt,
    elapsedDays = elapsedDays,
    intervalDays = intervalDays,
    curve = curve.map { it.toDomain() },
    history = history.map { it.toDomain() },
)

internal fun ReviewHistoryItemDto.toDomain() = ReviewHistoryItem(
    reviewedAt = reviewedAt,
    rating = rating.toDomain(),
    elapsedDays = elapsedDays,
    predictedRetrievability = predictedRetrievability.asProbability(),
    intervalDays = intervalDays,
)

/** Dividing the whole percentage gives exactly 0.85, never a slider value such as 0.8500000238. */
internal fun MemorySimulationInput.toDto() = MemorySimulationRequest(
    targetRetention = targetRetentionPercent / 100.0,
    reviews = reviews.map { SimulationReviewRequest(it.day, it.rating.toDto()) },
)

internal fun MemorySimulationDto.toDomain() = MemorySimulation(
    targetRetention = targetRetention,
    fsrsReviews = fsrs.reviews.map { it.toDomain() },
    fsrsSegments = fsrs.segments.map { it.toDomain() },
    sm2Reviews = sm2.reviews.map { it.toDomain() },
)

internal fun FsrsSimulatedReviewDto.toDomain() = FsrsSimulatedReview(
    day = day,
    rating = rating.toDomain(),
    predictedRetrievability = predictedRetrievability.asProbability(),
    stability = stability,
    difficulty = difficulty,
    intervalDays = intervalDays,
    nextReviewDay = nextReviewDay,
)

internal fun SimulationSegmentDto.toDomain() = SimulationSegment(startDay, endDay, points.map { it.toDomain() })

/** The contract nulls the three schedule fields together; a partly missing schedule is not usable either. */
internal fun Sm2SimulatedReviewDto.toDomain(): Sm2SimulatedReview =
    if (easeFactor == null || intervalDays == null || nextReviewDay == null) {
        Sm2SimulatedReview.OutOfRange(day, rating.toDomain())
    } else {
        Sm2SimulatedReview.Scheduled(day, rating.toDomain(), easeFactor, intervalDays, nextReviewDay)
    }
