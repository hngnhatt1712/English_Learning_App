package com.nhom21.english_learning_app.features.review

import com.nhom21.english_learning_app.domain.model.RoundResult
import java.math.BigDecimal
import java.math.RoundingMode
import java.text.NumberFormat
import java.util.Locale

internal enum class ResultUnlock { Round, Topic, Level, TopicCompleted, LevelCompleted }
internal data class RepairedItems(val count: Int, val total: Int)

/** Presentation only: never derives the authoritative streak from dates or learning events. */
internal fun streakCountUpStart(current: Int, previous: Int?, played: Boolean, motionEnabled: Boolean): Int? =
    previous?.takeIf { !played && motionEnabled && it >= 0 && it < current }

/** Shared by all CTAs and Back on one completion page. */
internal class RoundResultActionGate {
    private var taken = false

    fun run(action: () -> Unit) {
        if (taken) return
        taken = true
        action()
    }
}

/** Read-only display values from the retained server result, independent of repair attempts. */
internal data class RoundResultPresentation(
    val score: String,
    val passed: Boolean,
    val stars: Int,
    val correctCount: Int,
    val totalQuestions: Int,
    val bestStars: Int?,
    val isNewBest: Boolean,
    val repaired: RepairedItems?,
    val streakDays: Int?,
    val unlock: ResultUnlock?,
)

/** Preserve the server's decimal value; one fractional digit matches the existing Result convention. */
internal fun formatRoundPercent(
    value: Double, locale: Locale = Locale.getDefault(), minimumFractionDigits: Int = 1,
): String {
    val decimal = BigDecimal.valueOf(value).stripTrailingZeros()
    return NumberFormat.getNumberInstance(locale).apply {
        isGroupingUsed = false
        this.minimumFractionDigits = minimumFractionDigits
        maximumFractionDigits = decimal.scale().coerceAtLeast(minimumFractionDigits)
        roundingMode = RoundingMode.UNNECESSARY
    }.format(decimal)
}

internal fun RoundResult.presentation(
    repairedCount: Int = 0, repairTotal: Int = 0, locale: Locale = Locale.getDefault(),
): RoundResultPresentation = RoundResultPresentation(
    score = formatRoundPercent(scorePercent, locale),
    passed = passed,
    stars = stars,
    correctCount = correctCount,
    totalQuestions = totalQuestions,
    bestStars = bestStars,
    isNewBest = isNewBest,
    repaired = if (repairTotal > 0 && repairedCount in 0..repairTotal) RepairedItems(repairedCount, repairTotal) else null,
    streakDays = streak.current.takeIf { streak.lastLearningDate != null || streak.learnedToday || it > 0 },
    unlock = when {
        unlocks.levelCompleted -> ResultUnlock.LevelCompleted
        !unlocks.nextLevelId.isNullOrBlank() -> ResultUnlock.Level
        unlocks.topicCompleted -> ResultUnlock.TopicCompleted
        !unlocks.nextTopicId.isNullOrBlank() -> ResultUnlock.Topic
        !unlocks.nextRoundId.isNullOrBlank() -> ResultUnlock.Round
        else -> null
    },
)
