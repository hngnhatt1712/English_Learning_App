package com.nhom21.english_learning_app.data.remote.dto

import kotlinx.serialization.Serializable

/** Response-only. [UNKNOWN] is a level this app version does not know; `null` means the server sent none. */
@Serializable(with = MemoryLevelDtoSerializer::class)
enum class MemoryLevelDto(val wireName: String?) {
    NOT_REVIEWED("not_reviewed"),
    FORGETTING("forgetting"),
    FAIR("fair"),
    STRONG("strong"),
    UNKNOWN(null),
}

internal object MemoryLevelDtoSerializer : ResponseEnumSerializer<MemoryLevelDto>(
    "MemoryLevelDto", MemoryLevelDto.entries, MemoryLevelDto.UNKNOWN, MemoryLevelDto::wireName,
)

/** Response-only counterpart of [SrsRatingDto], which must stay free of an unknown value. */
@Serializable(with = ReviewedRatingDtoSerializer::class)
enum class ReviewedRatingDto(val wireName: String?) {
    AGAIN("again"),
    HARD("hard"),
    GOOD("good"),
    EASY("easy"),
    UNKNOWN(null),
}

internal object ReviewedRatingDtoSerializer : ResponseEnumSerializer<ReviewedRatingDto>(
    "ReviewedRatingDto", ReviewedRatingDto.entries, ReviewedRatingDto.UNKNOWN, ReviewedRatingDto::wireName,
)

/** Days until the next review for each rating, if the card were rated now. */
@Serializable
data class IntervalPreviewDto(val again: Int, val hard: Int, val good: Int, val easy: Int)

@Serializable
data class MemoryStateDto(val stability: Double, val difficulty: Double, val retrievability: Double)

/** `GET /flashcards/{vocabularyId}/memory` (api-contract section 7.7). */
@Serializable
data class FlashcardMemoryDto(
    val vocabularyId: String,
    val word: String,
    val meaning: String,
    val targetRetention: Double,
    val memory: MemoryStateDto?,
    val memoryLevel: MemoryLevelDto?,
    val lastReviewedAt: String?,
    val nextReviewAt: String?,
    val elapsedDays: Int?,
    val intervalDays: Int?,
    val curve: List<MemoryCurvePointDto>,
    val history: List<ReviewHistoryItemDto>,
)

/** [day] counts from the latest review in a word's curve, and from the first review in a simulation. */
@Serializable
data class MemoryCurvePointDto(val day: Int, val retrievability: Double)

@Serializable
data class ReviewHistoryItemDto(
    val reviewedAt: String,
    val rating: ReviewedRatingDto,
    val elapsedDays: Int?,
    val predictedRetrievability: Double?,
    val intervalDays: Int,
)

/**
 * `POST /flashcards/memory/simulate`.
 *
 * Request properties must not have default values: `encodeDefaults` is off, so a property equal to its
 * default would be left out of the body and the server would answer 422.
 */
@Serializable
data class MemorySimulationRequest(
    val targetRetention: Double,
    val reviews: List<SimulationReviewRequest>,
)

/** No default values, for the same reason as [MemorySimulationRequest]. */
@Serializable
data class SimulationReviewRequest(val day: Int, val rating: SrsRatingDto)

@Serializable
data class MemorySimulationDto(
    val targetRetention: Double,
    val fsrs: FsrsSimulationDto,
    val sm2: Sm2SimulationDto,
)

@Serializable
data class FsrsSimulationDto(
    val reviews: List<FsrsSimulatedReviewDto>,
    val segments: List<SimulationSegmentDto>,
)

@Serializable
data class FsrsSimulatedReviewDto(
    val day: Int,
    val rating: ReviewedRatingDto,
    val predictedRetrievability: Double?,
    val stability: Double,
    val difficulty: Double,
    val intervalDays: Int,
    val nextReviewDay: Int,
)

@Serializable
data class SimulationSegmentDto(
    val startDay: Int,
    val endDay: Int,
    val points: List<MemoryCurvePointDto>,
)

@Serializable
data class Sm2SimulationDto(val reviews: List<Sm2SimulatedReviewDto>)

/** The three nullable fields are all `null` once the SM-2 schedule is out of range (decision I2). */
@Serializable
data class Sm2SimulatedReviewDto(
    val day: Int,
    val rating: ReviewedRatingDto,
    val easeFactor: Double?,
    val intervalDays: Int?,
    val nextReviewDay: Int?,
)
