package com.nhom21.english_learning_app.domain.model

import kotlin.math.roundToInt

/**
 * How well a word is remembered, as decided by the server. Never derive it from a retrievability.
 * [UNKNOWN] is a level this app version does not know. Hide the level for [UNKNOWN] and for `null`.
 */
enum class MemoryLevel { NOT_REVIEWED, FORGETTING, FAIR, STRONG, UNKNOWN }

/** A rating read back from the server. [FlashcardRating] is the type to send, and has no unknown value. */
enum class ReviewedRating { AGAIN, HARD, GOOD, EASY, UNKNOWN }

/** Days until the next review for each rating, if the card were rated now. */
data class IntervalPreview(val again: Int, val hard: Int, val good: Int, val easy: Int)

/**
 * [stability] is in days and [difficulty] is 1..10.
 * [retrievability] is a probability 0..1, or `null` when the server value was unusable.
 */
data class MemoryState(val stability: Double, val difficulty: Double, val retrievability: Double?)

/** Memory details of one word. [memory] is `null` when the word is unreviewed or the server has no FSRS state. */
data class WordMemory(
    val vocabularyId: String,
    val word: String,
    val meaning: String,
    val targetRetention: Double,
    val memory: MemoryState?,
    val memoryLevel: MemoryLevel?,
    val lastReviewedAt: String?,
    val nextReviewAt: String?,
    val elapsedDays: Int?,
    val intervalDays: Int?,
    /** Days count from the latest review. Today is at [elapsedDays], which can lie past the last point. */
    val curve: List<MemoryCurvePoint>,
    /** Newest first. */
    val history: List<ReviewHistoryItem>,
)

/** [retrievability] is `null` only when the server value was unusable; the point keeps its place in the curve. */
data class MemoryCurvePoint(val day: Int, val retrievability: Double?)

data class ReviewHistoryItem(
    val reviewedAt: String,
    val rating: ReviewedRating,
    val elapsedDays: Int?,
    val predictedRetrievability: Double?,
    val intervalDays: Int,
)

/**
 * Whole percentage for display, rounded down so that 0.8999 never shows as 90%.
 *
 * Goes through the integer number of 1/10000 the server rounded to. `floor(0.58 * 100)` would give 57.
 */
fun retrievabilityPercent(retrievability: Double): Int = (retrievability * 10_000).roundToInt() / 100

/**
 * True right after the learner pressed Again: the word is due again today although its retrievability is 1.0.
 * Show "review again today" instead of a percentage.
 */
fun needsReviewToday(memoryLevel: MemoryLevel?, intervalDays: Int?): Boolean =
    memoryLevel == MemoryLevel.FORGETTING && intervalDays == 0
