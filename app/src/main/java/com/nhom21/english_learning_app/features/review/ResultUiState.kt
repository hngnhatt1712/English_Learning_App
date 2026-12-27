package com.nhom21.english_learning_app.features.review

import com.nhom21.english_learning_app.domain.model.QuizResult
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.Streak
import com.nhom21.english_learning_app.features.round.Round1UiState
import com.nhom21.english_learning_app.features.round.Round2UiState
import com.nhom21.english_learning_app.features.round.Round3UiState
import com.nhom21.english_learning_app.features.round.Round4UiState
import com.nhom21.english_learning_app.features.round.Round5UiState
import java.math.BigDecimal
import java.math.RoundingMode
import java.util.Locale

internal enum class ResultKind { Round, Quiz }

internal enum class ResultButton { Continue, RetryForStars, Retry, BackToLesson }

/** The third card. Only a Round has stars; a Quiz shows its number of correct answers. */
internal sealed interface ResultTally {
    data class Stars(val count: Int) : ResultTally
    data class CorrectAnswers(val correct: Int, val total: Int) : ResultTally
}

/**
 * Everything a result page shows. Values come from the submitted server result and are never recalculated.
 * A null [scorePercent] or [streakDays] means "not known", which is different from zero.
 */
internal data class ResultUiState(
    val id: String,
    val kind: ResultKind,
    val passed: Boolean,
    val scorePercent: Double?,
    val streakDays: Int?,
    val tally: ResultTally,
    val passThresholdPercent: Int? = null,
) {
    /** A Quiz has no pass gate, so only a failed Round tells the learner which score is needed. */
    val requiredPercent: Int? get() = passThresholdPercent.takeIf { kind == ResultKind.Round && !passed }

    /** Main action first. */
    fun buttons(canRetry: Boolean): List<ResultButton> = when {
        kind == ResultKind.Quiz -> listOfNotNull(ResultButton.Continue, ResultButton.Retry.takeIf { canRetry })
        !passed -> listOfNotNull(ResultButton.Retry.takeIf { canRetry }, ResultButton.BackToLesson)
        tally is ResultTally.Stars && tally.count < MaxStars ->
            listOfNotNull(ResultButton.Continue, ResultButton.RetryForStars.takeIf { canRetry })
        else -> listOf(ResultButton.Continue)
    }
}

internal const val MaxStars = 3

internal fun Round1UiState.Completed.toResultUiState(): ResultUiState =
    result?.toResultUiState(resultId) ?: roundResultUiState(resultId, passed = true, stars = stars)

internal fun Round2UiState.Completed.toResultUiState(): ResultUiState =
    result?.toResultUiState(resultId) ?: roundResultUiState(resultId, passed, stars, scorePercent, streak)

internal fun Round3UiState.Completed.toResultUiState(): ResultUiState = result.toResultUiState(resultId)

internal fun Round4UiState.Completed.toResultUiState(): ResultUiState = result.toResultUiState(resultId)

internal fun Round5UiState.Completed.toResultUiState(): ResultUiState = result.toResultUiState(resultId)

internal fun QuizResult.toResultUiState(): ResultUiState = ResultUiState(
    id = quizAttemptId,
    kind = ResultKind.Quiz,
    passed = passed,
    scorePercent = scorePercent,
    streakDays = streak.knownDays(),
    tally = ResultTally.CorrectAnswers(correctCount, totalQuestions),
)

private fun RoundResult.toResultUiState(resultId: Long): ResultUiState =
    roundResultUiState(resultId, passed, stars, scorePercent, streak, passThresholdPercent)

private fun roundResultUiState(
    resultId: Long, passed: Boolean, stars: Int,
    scorePercent: Double? = null, streak: Streak? = null, passThresholdPercent: Int? = null,
) = ResultUiState(
    id = resultId.toString(),
    kind = ResultKind.Round,
    passed = passed,
    scorePercent = scorePercent,
    streakDays = streak?.knownDays(),
    tally = ResultTally.Stars(stars.coerceIn(0, MaxStars)),
    passThresholdPercent = passThresholdPercent,
)

private fun Streak.knownDays(): Int? = current.takeIf { it > 0 || learnedToday || lastLearningDate != null }

/** The result cards are Vietnamese in every device language, so their decimal mark is always a comma. */
private val ResultLocale = Locale.forLanguageTag("vi-VN")

/** "100", "87,5". Extra digits are cut, never rounded up: 79,6 must not look like the 80 of the next star. */
internal fun formatResultPercent(value: Double): String = formatRoundPercent(
    BigDecimal.valueOf(value).setScale(1, RoundingMode.FLOOR).toDouble(), ResultLocale, minimumFractionDigits = 0,
)

/** Shared by every action of one result: a second quick tap must not navigate again. */
internal class ResultTapGuard(private val now: () -> Long) {
    private var last: Long? = null

    fun run(action: () -> Unit) {
        val time = now()
        if (last?.let { time - it < IntervalMillis } == true) return
        last = time
        action()
    }

    private companion object { const val IntervalMillis = 600L }
}
