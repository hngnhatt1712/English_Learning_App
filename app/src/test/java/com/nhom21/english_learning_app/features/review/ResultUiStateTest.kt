package com.nhom21.english_learning_app.features.review

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import com.nhom21.english_learning_app.domain.model.QuizKind
import com.nhom21.english_learning_app.domain.model.QuizResult
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.RoundUnlocks
import com.nhom21.english_learning_app.domain.model.Streak
import com.nhom21.english_learning_app.features.round.Round1UiState
import com.nhom21.english_learning_app.features.round.Round2UiState
import com.nhom21.english_learning_app.features.round.Round3UiState
import com.nhom21.english_learning_app.features.round.Round4UiState
import com.nhom21.english_learning_app.features.round.Round5UiState
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ResultUiStateTest {
    @Test
    fun percentKeepsTheServerValueWithoutTrailingZeroOrRoundingUp() {
        val expected = mapOf(
            0.0 to "0", 66.7 to "66,7", 70.0 to "70", 79.6 to "79,6", 87.5 to "87,5", 100.0 to "100", 79.96 to "79,9",
        )
        expected.forEach { (value, text) -> assertEquals(text, formatResultPercent(value)) }
    }

    @Test
    fun everyRoundMapsTheSameServerResultToTheSameState() {
        val result = round(score = 87.5, stars = 2)
        val expected = ResultUiState(
            id = "7", kind = ResultKind.Round, passed = true, scorePercent = 87.5, streakDays = 4,
            tally = ResultTally.Stars(2), passThresholdPercent = 70,
        )
        val states = listOf(
            Round1UiState.Completed(learnedWords = 10, stars = 2, resultId = 7, result = result).toResultUiState(),
            Round2UiState.Completed(7, 8, 2, true, resultId = 7, result = result).toResultUiState(),
            Round3UiState.Completed(result, 7).toResultUiState(),
            Round4UiState.Completed(result, 7).toResultUiState(),
            Round5UiState.Completed(result, 7).toResultUiState(),
        )
        states.forEach { assertEquals(expected, it) }
    }

    @Test
    fun starsAreFromThisRunNotTheBestRun() {
        assertEquals(ResultTally.Stars(1), Round3UiState.Completed(round(70.0, stars = 1), 1).toResultUiState().tally)
    }

    @Test
    fun missingValuesStayUnknownInsteadOfZero() {
        val state = Round1UiState.Completed(learnedWords = 10, stars = 3).toResultUiState()
        assertNull(state.scorePercent)
        assertNull(state.streakDays)
        assertEquals(listOf(ResultButton.Continue), state.buttons(canRetry = false))
        val noStreak = Round3UiState.Completed(round(100.0, 3).copy(streak = Streak(0, null, false)), 1)
        assertNull(noStreak.toResultUiState().streakDays)
    }

    @Test
    fun passedRoundOffersReplayOnlyBelowThreeStarsAndOnlyWhenSupported() {
        val twoStars = Round4UiState.Completed(round(80.0, 2), 1).toResultUiState()
        assertEquals(listOf(ResultButton.Continue, ResultButton.RetryForStars), twoStars.buttons(canRetry = true))
        assertEquals(listOf(ResultButton.Continue), twoStars.buttons(canRetry = false))
        assertNull(twoStars.requiredPercent)
        val threeStars = Round4UiState.Completed(round(100.0, 3), 1).toResultUiState()
        assertEquals(listOf(ResultButton.Continue), threeStars.buttons(canRetry = true))
    }

    @Test
    fun failedRoundShowsTheServerThresholdAndRetriesFirst() {
        val failed = round(66.7, 0, passed = false).copy(passThresholdPercent = 75)
        val state = Round5UiState.Completed(failed, 1).toResultUiState()
        assertEquals(75, state.requiredPercent)
        assertEquals(listOf(ResultButton.Retry, ResultButton.BackToLesson), state.buttons(canRetry = true))
        assertEquals(listOf(ResultButton.BackToLesson), state.buttons(canRetry = false))
    }

    @Test
    fun quizzesShowCorrectAnswersAndNeverStarsOrAThreshold() {
        for (kind in listOf(QuizKind.VOCABULARY_QUIZ, QuizKind.GRAMMAR_QUIZ)) for (passed in listOf(true, false)) {
            val state = QuizResult(
                quizAttemptId = "attempt", kind = kind, totalQuestions = 10, correctCount = if (passed) 8 else 3,
                scorePercent = if (passed) 80.0 else 30.0, passed = passed, results = emptyList(),
                streak = Streak(2, "2026-12-26", true), completedAt = "2026-12-26T03:00:00Z",
            ).toResultUiState()
            assertEquals(ResultTally.CorrectAnswers(if (passed) 8 else 3, 10), state.tally)
            assertEquals(passed, state.passed)
            assertEquals(2, state.streakDays)
            assertNull(state.requiredPercent)
            assertEquals(listOf(ResultButton.Continue, ResultButton.Retry), state.buttons(canRetry = true))
        }
    }

    @Test
    fun aQuickSecondTapIsIgnoredButALaterOneWorks() {
        var now = 1_000L
        var opened = 0
        val guard = ResultTapGuard { now }
        guard.run { opened++ }
        now += 200
        guard.run { opened++ }
        assertEquals(1, opened)
        now += 600
        guard.run { opened++ }
        assertEquals(2, opened)
    }

    @Test
    fun cardTextIsReadableInBothThemes() {
        ResultStatTone.entries.forEach { tone ->
            assertTrue("$tone label", contrast(ResultBandInk, tone.band) >= 4.5)
            assertTrue("$tone light", contrast(tone.number(dark = false), OwlaColors.LightSurface) >= 4.5)
            assertTrue("$tone dark", contrast(tone.number(dark = true), OwlaColors.DarkSurface) >= 4.5)
        }
    }

    private fun contrast(first: Color, second: Color): Double {
        val (dark, light) = listOf(first.luminance(), second.luminance()).sorted()
        return (light + 0.05) / (dark + 0.05)
    }

    private fun round(score: Double, stars: Int, passed: Boolean = true) = RoundResult(
        roundId = "round", totalQuestions = 8, correctCount = 7, scorePercent = score, passed = passed,
        passThresholdPercent = 70, stars = stars, bestStars = 3, bestScorePercent = 100.0, isNewBest = false,
        attempts = 2, results = emptyList(), unlocks = RoundUnlocks(null, false, null, false, null),
        streak = Streak(4, "2026-12-26", true),
    )
}
