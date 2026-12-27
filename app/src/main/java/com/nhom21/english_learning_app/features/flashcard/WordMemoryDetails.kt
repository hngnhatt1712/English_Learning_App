package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.core.ui.components.hasForgettingCurve
import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import com.nhom21.english_learning_app.domain.model.MemoryDisplay
import com.nhom21.english_learning_app.domain.model.ReviewHistoryItem
import com.nhom21.english_learning_app.domain.model.ReviewInterval
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.WordMemory
import com.nhom21.english_learning_app.domain.model.retrievabilityPercent
import kotlin.math.roundToInt

/** Everything the word memory screen shows, ready to be put into words. Every number comes from the server. */
internal data class WordMemoryDetails(
    val word: String,
    val meaning: String,
    val display: MemoryDisplay?,
    /** Null when the server sent a level without a usable retrievability. The level still shows. */
    val guess: MemoryGuess?,
    val schedule: ReviewSchedule?,
    val chart: WordMemoryChart?,
    /** Whole days. 0 means less than one day. */
    val stabilityDays: Int?,
    val difficulty: Double?,
    val history: List<MemoryHistoryEntry>,
)

/** What Owla says about the word. */
internal sealed interface MemoryGuess {
    data object FirstReview : MemoryGuess
    data object ReviewToday : MemoryGuess
    data class Percent(val value: Int, val due: Boolean) : MemoryGuess

    /** The server has no memory state: SM-2, or a card it cannot read. */
    data object Unavailable : MemoryGuess
}

internal sealed interface ReviewSchedule {
    /** Forgotten at the latest review. */
    data object AgainToday : ReviewSchedule
    data object Today : ReviewSchedule
    data class In(val days: Int, val nextReviewAt: String?) : ReviewSchedule
    data class Overdue(val days: Int) : ReviewSchedule

    companion object {
        /** Both numbers are days counted by the server, so the clock of the device plays no part. */
        fun of(elapsedDays: Int?, intervalDays: Int?, nextReviewAt: String?): ReviewSchedule? {
            if (elapsedDays == null || intervalDays == null) return null
            val remaining = intervalDays - elapsedDays
            return when {
                intervalDays == 0 -> AgainToday
                remaining > 0 -> In(remaining, nextReviewAt)
                remaining == 0 -> Today
                else -> Overdue(-remaining)
            }
        }
    }
}

internal data class WordMemoryChart(
    val curve: List<MemoryCurvePoint>,
    val targetRetention: Double,
    val today: Today?,
    val dueDay: Int?,
) {
    /** [percent] is null when a percentage would mislead, right after the word was forgotten. */
    data class Today(val day: Int, val retrievability: Double, val percent: Int?)
}

internal data class MemoryHistoryEntry(
    val reviewedAt: String,
    val rating: ReviewedRating,
    val predictedPercent: Int?,
    val next: ReviewInterval?,
)

internal fun WordMemory.toDetails(): WordMemoryDetails {
    val percent = memory?.retrievability?.let(::retrievabilityPercent)
    val display = MemoryDisplay.of(memoryLevel, intervalDays, memory?.retrievability)
    val schedule = ReviewSchedule.of(elapsedDays, intervalDays, nextReviewAt)
    val forgotten = display == MemoryDisplay.ReviewToday || memory != null && schedule == ReviewSchedule.AgainToday
    return WordMemoryDetails(
        word = word,
        meaning = meaning,
        display = display,
        guess = when {
            display == MemoryDisplay.NotReviewed -> MemoryGuess.FirstReview
            forgotten -> MemoryGuess.ReviewToday
            percent != null -> MemoryGuess.Percent(percent, due = schedule is ReviewSchedule.Today || schedule is ReviewSchedule.Overdue)
            display == null -> MemoryGuess.Unavailable
            else -> null
        },
        schedule = schedule,
        chart = memory?.takeIf { hasForgettingCurve(listOf(curve)) }?.let { state ->
            WordMemoryChart(
                curve = curve,
                targetRetention = targetRetention,
                today = if (elapsedDays == null || state.retrievability == null) null
                    else WordMemoryChart.Today(elapsedDays, state.retrievability, percent.takeUnless { forgotten }),
                // A forgotten word is due from the moment it was forgotten, which today's label already says.
                dueDay = intervalDays?.takeIf { it > 0 },
            )
        },
        stabilityDays = memory?.stability?.let { if (it < 1) 0 else it.roundToInt() },
        difficulty = memory?.difficulty,
        history = history.map { it.toEntry() },
    )
}

private fun ReviewHistoryItem.toEntry() = MemoryHistoryEntry(
    reviewedAt = reviewedAt,
    rating = rating,
    // A second review on the same day is always predicted at 100%. That says nothing, and looks wrong next to "Again".
    predictedPercent = predictedRetrievability?.takeIf { elapsedDays != 0 }?.let(::retrievabilityPercent),
    next = ReviewInterval.of(intervalDays),
)
