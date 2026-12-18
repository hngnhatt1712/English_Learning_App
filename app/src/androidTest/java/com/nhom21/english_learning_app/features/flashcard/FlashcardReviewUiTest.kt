package com.nhom21.english_learning_app.features.flashcard

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard
import com.nhom21.english_learning_app.domain.model.Vocabulary
import com.nhom21.english_learning_app.domain.model.VocabularyStatus
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

/** Rendering/wiring regression only. Real API acceptance is an independent opt-in suite. */
class FlashcardReviewUiTest {
    @get:Rule val compose = createComposeRule()
    private val ratings = listOf("Again", "Hard", "Good", "Easy")
    private val cards = listOf(card("apple", "quả táo"), card("milk", "sữa"))
    private fun ready() = FlashcardUiState(loading = false, loaded = true, cards = cards,
        ownerGeneration = "test-owner-generation", queueGeneration = 1)

    @Test fun frontHidesAnswerAndEachNewCardUsesItsOwnEventIdentity() {
        var state by mutableStateOf(ready())
        val flips = mutableListOf<ReviewCardKey>()
        val submissions = mutableListOf<Pair<ReviewCardKey, FlashcardRating>>()
        compose.setContent {
            FlashcardScreen(state, { key -> flips.add(key); state = state.copy(back = true) },
                { key, rating -> submissions.add(key to rating) }, {}, {}, {})
        }
        compose.onNodeWithText("quả táo", useUnmergedTree = true).assertDoesNotExist()
        ratings.forEach { compose.onNodeWithText(it).assertDoesNotExist() }
        compose.onNodeWithText("SHOW ANSWER").performScrollTo().performClick()
        compose.onNodeWithText("quả táo", useUnmergedTree = true).assertExists()
        compose.onNodeWithText("Good").performScrollTo().performClick()
        val first = checkNotNull(state.cardKey)
        assertEquals(listOf(first to FlashcardRating.GOOD), submissions)
        compose.runOnIdle { state = state.copy(reviewed = 1, back = false) }
        compose.onNodeWithText("sữa", useUnmergedTree = true).assertDoesNotExist()
        ratings.forEach { compose.onNodeWithText(it).assertDoesNotExist() }
        compose.onNodeWithText("SHOW ANSWER").performScrollTo().performClick()
        compose.onNodeWithText("Easy").performScrollTo().performClick()
        val second = checkNotNull(state.cardKey)
        assertEquals(listOf(first, second), flips)
        assertEquals(listOf(first to FlashcardRating.GOOD, second to FlashcardRating.EASY), submissions)
    }

    @Test fun submittingKeepsTheAnswerAndDisablesEveryRatingAndExit() {
        compose.setContent { FlashcardScreen(ready().copy(back = true, submitting = true), { _ -> },
            { _, _ -> }, {}, {}, {}) }
        compose.onNodeWithText("quả táo", useUnmergedTree = true).assertExists()
        ratings.forEach { compose.onNodeWithText(it).performScrollTo().assertIsNotEnabled() }
        compose.onNodeWithContentDescription("Close review").assertIsNotEnabled()
        compose.onNodeWithText("SHOW ANSWER").assertDoesNotExist()
    }

    @Test fun ambiguousOrStaleRatingOffersReturnWithoutAResubmitControl() {
        var state by mutableStateOf(ready().copy(back = true, uncertain = true,
            selected = FlashcardRating.GOOD, error = ApiErrorType.NETWORK))
        var returns = 0
        compose.setContent { FlashcardScreen(state, { _ -> }, { _, _ -> }, {}, { returns++ }, {}) }
        fun assertNoResubmit() {
            ratings.forEach { compose.onNodeWithText(it).assertDoesNotExist() }
            compose.onNodeWithText("Try again").assertDoesNotExist()
            compose.onNodeWithText("Return to library").performScrollTo().performClick()
        }
        assertNoResubmit()
        compose.runOnIdle { state = state.copy(uncertain = false, stale = true, error = ApiErrorType.NOT_FOUND) }
        assertNoResubmit()
        assertEquals(2, returns)
    }

    @Test fun incompletePaginationIsAnErrorRatherThanEmptyOrCompletion() {
        var retries = 0
        compose.setContent { FlashcardScreen(FlashcardUiState(loading = false,
            error = ApiErrorType.NETWORK, paginationError = ApiErrorType.NETWORK, failedPage = 2),
            { _ -> }, { _, _ -> }, { retries++ }, {}, {}) }
        compose.onNodeWithText("No words to review").assertDoesNotExist()
        compose.onNodeWithText("Review complete!").assertDoesNotExist()
        ratings.forEach { compose.onNodeWithText(it).assertDoesNotExist() }
        compose.onNodeWithText("Try again").performScrollTo().performClick()
        assertEquals(1, retries)
    }

    private fun card(word: String, meaning: String) = ReviewFlashcard(Vocabulary(word, "topic", "level",
        word, meaning, "noun", "/test/", null, null, "https://example.com/$word.mp3",
        VocabularyStatus.IN_FLASHCARD, true), 0, 0, 2.5, null, "2026-12-11T00:00:00Z")
}
