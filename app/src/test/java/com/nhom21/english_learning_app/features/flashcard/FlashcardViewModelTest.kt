package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.MainDispatcherRule
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.FlashcardRating.AGAIN
import com.nhom21.english_learning_app.domain.model.FlashcardRating.EASY
import com.nhom21.english_learning_app.domain.model.FlashcardRating.GOOD
import com.nhom21.english_learning_app.domain.model.FlashcardRating.HARD
import com.nhom21.english_learning_app.domain.usecase.GetFlashcardReviewUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitFlashcardRatingUseCase
import com.nhom21.english_learning_app.features.flashcard.FakeFlashcardServer.Companion.Offline
import com.nhom21.english_learning_app.features.flashcard.FakeFlashcardServer.Companion.http
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withContext
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class FlashcardViewModelTest {
    @get:Rule val main = MainDispatcherRule()

    private val tokens = TokenManager(InMemoryPreferencesDataStore())
    private lateinit var viewModel: FlashcardViewModel

    /** What Home was told, one entry per notification. */
    private val confirmations = mutableListOf<Boolean>()

    private val state get() = viewModel.uiState.value
    private val phase get() = state.phase
    private val word get() = phase.pass?.card?.vocabulary?.id
    private val progress get() = "${state.progress.done}/${state.progress.total}"

    // region Counters and passes

    @Test
    fun forgottenWordReturnsAndProgressFollowsTheContractExample() = runTest {
        open(FakeFlashcardServer("A", "B", "C"))
        assertEquals("0/3", progress)

        rate("A", GOOD); assertEquals("1/3", progress)
        rate("B", AGAIN); assertEquals("1/3", progress)
        rate("C", GOOD)

        // The queue was read again: B is back, face up, and the reload did not move the progress.
        assertEquals("2/3", progress)
        assertEquals("B", word)
        assertFront()
        assertEquals(ReviewPassKind.Forgotten, phase.pass?.kind)

        rate("B", GOOD)
        assertEquals("3/3", progress)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals(4, state.progress.ratings)
        assertEquals(3, state.progress.done)
    }

    @Test
    fun lastCardWaitsForTheServerBeforeCompleting() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        val gate = CompletableDeferred<Unit>()
        server.onReview = { gate.await(); null }

        rate("A", GOOD)

        assertTrue(phase is ReviewPhase.Checking)
        assertEquals("1/1", progress)
        gate.complete(Unit); advanceUntilIdle()
        assertEquals(ReviewPhase.Complete, phase)
    }

    @Test
    fun aSingleWordCanBeForgottenAgainAndAgain() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        val keys = mutableSetOf(state.cardKey)

        repeat(6) {
            rate("A", AGAIN)
            assertEquals("A", word)
            assertFront()
            assertTrue("a returning card needs a new key", keys.add(state.cardKey))
            assertEquals("0/1", progress)
        }

        rate("A", HARD)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals("1/1", progress)
        assertEquals(7, server.saved.size)
    }

    @Test
    fun sm2ForgottenWordLeavesTheQueueAndTheSessionStillCompletes() = runTest {
        open(FakeFlashcardServer("A", "B", forgottenStaysDue = false))
        rate("A", AGAIN)
        rate("B", GOOD)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals(1, state.progress.done)
    }

    @Test
    fun sm2CompletesEvenWhenEveryWordWasForgotten() = runTest {
        open(FakeFlashcardServer("A", forgottenStaysDue = false))
        rate("A", AGAIN)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals("0/0", progress)
    }

    @Test
    fun openingWithoutDueWordsIsEmptyNotComplete() = runTest {
        open(FakeFlashcardServer())
        assertEquals(ReviewPhase.Empty, phase)
    }

    @Test
    fun wordThatBecomesDueDuringTheSessionJoinsTheNextPass() = runTest {
        val server = FakeFlashcardServer("A", "B")
        open(server)
        rate("A", GOOD)
        server.due += "N"
        rate("B", AGAIN)

        assertEquals(ReviewPassKind.Mixed, phase.pass?.kind)
        assertEquals("1/3", progress)
        rate("B", GOOD)
        rate("N", EASY)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals("3/3", progress)
    }

    @Test
    fun forgettingAWordAfterKnowingItTakesItBackOut() {
        val known = ReviewProgress().withServerTotal(2).rated("A", GOOD)
        assertEquals(1, known.done)
        val forgotten = known.rated("A", AGAIN)
        assertEquals(0, forgotten.done)
        assertTrue(forgotten.isForgotten("A"))
        assertEquals(2, forgotten.ratings)
    }

    // endregion

    // region Paging

    @Test
    fun everyPageIsLoadedBeforeTheFirstRating() = runTest {
        val server = FakeFlashcardServer("A", "B", "C", "D", "E")
        open(server, pageSize = 2)
        assertEquals(listOf(1, 2, 3), server.pages)
        assertEquals(listOf("A", "B", "C", "D", "E"), passWords())
        assertEquals("0/5", progress)
    }

    @Test
    fun wordSkippedByAShiftedPageIsPickedUpByTheNextCheck() = runTest {
        val server = FakeFlashcardServer("A", "B", "C", "D")
        // Between the two pages A is rated elsewhere and E becomes due: same total, but C moves to page 1.
        server.afterPage = { page -> if (page == 1) { server.due -= "A"; server.due += "E"; server.afterPage = {} } }
        open(server, pageSize = 2)
        assertEquals(listOf("A", "B", "D", "E"), passWords())

        listOf("A", "B", "D", "E").forEach { rate(it, GOOD) }

        assertEquals(listOf("C"), passWords())
        assertEquals("4/5", progress)
        rate("C", GOOD)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals("5/5", progress)
    }

    @Test
    fun manyPagesOfForgottenWordsComeBackWithoutDuplicates() = runTest {
        val server = FakeFlashcardServer("A", "B", "C", "D", "E")
        open(server, pageSize = 2)
        listOf("A" to AGAIN, "B" to GOOD, "C" to AGAIN, "D" to AGAIN, "E" to GOOD).forEach { (id, rating) -> rate(id, rating) }
        assertEquals(listOf("A", "C", "D"), passWords())
        assertEquals("2/5", progress)
        assertEquals(listOf(1, 2, 3, 1, 2), server.pages)
    }

    // endregion

    // region Reload errors

    @Test
    fun failedCheckNeverCompletesAndRetryContinues() = runTest {
        val server = FakeFlashcardServer("A", "B")
        open(server)
        rate("A", GOOD)
        server.onReview = { Offline }
        rate("B", AGAIN)

        assertEquals(ReviewPhase.CheckFailed(Offline, unconfirmed = null), phase)
        assertEquals("1/2", progress)
        viewModel.retry(); settle()
        assertTrue(phase is ReviewPhase.CheckFailed)

        server.onReview = { null }
        viewModel.retry(); settle()
        assertEquals("B", word)
        assertFront()
        assertEquals("1/2", progress)
        assertEquals("retrying the check must not rate anything", 2, server.posts.size)
    }

    @Test
    fun firstLoadErrorCanBeRetried() = runTest {
        val server = FakeFlashcardServer("A")
        server.onReview = { Offline }
        open(server)
        assertEquals(ReviewPhase.LoadFailed(Offline), phase)

        server.onReview = { null }
        viewModel.retry()
        assertEquals(ReviewPhase.Loading, phase)
        advanceUntilIdle()
        assertEquals("A", word)
    }

    @Test
    fun retryOutsideAnErrorDoesNothing() = runTest {
        val server = FakeFlashcardServer("A", "B")
        open(server)
        viewModel.flip(key())
        val before = state
        viewModel.retry(); settle()
        assertEquals(before, state)
        assertEquals(listOf(1), server.pages)
    }

    // endregion

    // region One POST per tap

    @Test
    fun fastTapsSendOneRating() = runTest {
        val server = FakeFlashcardServer("A", "B")
        open(server)
        val key = key()
        viewModel.flip(key)
        viewModel.rate(key, GOOD)
        viewModel.rate(key, GOOD)
        viewModel.rate(key, EASY)
        advanceUntilIdle()
        viewModel.rate(key, EASY)
        advanceUntilIdle()
        assertEquals(listOf("A" to GOOD), server.posts)
        assertEquals("B", word)
    }

    @Test
    fun tapsAreIgnoredWhileCheckingForMoreWords() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        val gate = CompletableDeferred<Unit>()
        server.onReview = { gate.await(); null }
        val key = key()
        rate("A", AGAIN)
        assertTrue(phase is ReviewPhase.Checking)
        viewModel.rate(key, GOOD)
        viewModel.flip(key)
        viewModel.retry()
        advanceUntilIdle()
        assertTrue(phase is ReviewPhase.Checking)
        gate.complete(Unit); advanceUntilIdle()
        assertEquals(listOf("A" to AGAIN), server.posts)
    }

    @Test
    fun aCardMustBeFlippedFirst() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        viewModel.rate(key(), GOOD); advanceUntilIdle()
        assertTrue(server.posts.isEmpty())
    }

    // endregion

    // region Failed ratings

    @Test
    fun ambiguousRatingThatWasSavedIsCountedWithoutASecondPost() = runTest {
        for (failure in listOf(Offline, http(408, ApiErrorType.UNKNOWN), http(500, ApiErrorType.INTERNAL_ERROR), http(503, ApiErrorType.UNKNOWN))) {
            val server = FakeFlashcardServer("A", "B")
            open(server)
            server.onRate = { id -> server.save(id, GOOD); failure }
            rate("A", GOOD)

            assertTrue("$failure", phase is ReviewPhase.Unconfirmed)
            assertEquals("0/2", progress)
            assertEquals("nothing is sent by itself", 1, server.posts.size)

            viewModel.retry(); settle()
            assertEquals("B", word)
            assertEquals("1/2", progress)
            assertEquals(1, server.posts.size)
            assertEquals(listOf(false, true), confirmations)
        }
    }

    @Test
    fun ambiguousRatingThatWasLostIsRatedAgainByTheLearner() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        server.onRate = { Offline }
        rate("A", GOOD)
        viewModel.retry(); settle()

        assertEquals("A", word)
        assertFront()
        assertEquals("0/1", progress)
        assertEquals(listOf(false), confirmations)

        server.onRate = { null }
        rate("A", GOOD)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals(listOf("A" to GOOD), server.saved)
    }

    @Test
    fun ambiguousRatingSurvivesAFailedCheck() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        server.onRate = { id -> server.save(id, GOOD); Offline }
        rate("A", GOOD)
        server.onReview = { Offline }
        viewModel.retry(); settle()
        assertEquals(ReviewPhase.CheckFailed(Offline, UnconfirmedRating("A", GOOD)), phase)

        server.onReview = { null }
        viewModel.retry(); settle()
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals("1/1", progress)
        assertEquals(1, server.posts.size)
    }

    @Test
    fun removedCardIsSkippedAndNotCounted() = runTest {
        val server = FakeFlashcardServer("A", "B")
        open(server)
        server.onRate = { id -> if (id == "A") { server.due -= "A"; http(404, ApiErrorType.NOT_FOUND) } else null }
        rate("A", GOOD)

        assertEquals("B", word)
        assertTrue((phase as ReviewPhase.Reviewing).previousRemoved)
        assertEquals("0/2", progress)

        rate("B", GOOD)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals("1/1", progress)
    }

    @Test
    fun onlyCardRemovedLeavesAnEmptyQueue() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        server.onRate = { server.due -= "A"; http(404, ApiErrorType.NOT_FOUND) }
        rate("A", GOOD)
        assertEquals(ReviewPhase.Empty, phase)
    }

    @Test
    fun rejectedRatingKeepsTheCardAndCanBeSentAgain() = runTest {
        for (failure in listOf(http(401, ApiErrorType.UNAUTHORIZED), http(422, ApiErrorType.VALIDATION_ERROR), http(429, ApiErrorType.RATE_LIMITED))) {
            val server = FakeFlashcardServer("A")
            open(server)
            server.onRate = { failure }
            val key = key()
            rate("A", HARD)
            assertEquals(ReviewPhase.Reviewing(requireNotNull(phase.pass), back = true, rejected = RejectedRating(HARD, failure)), phase)
            assertEquals(key, state.cardKey)
            assertTrue(confirmations.isEmpty())

            server.onRate = { null }
            viewModel.rate(key, HARD); settle()
            assertEquals(ReviewPhase.Complete, phase)
            assertEquals(listOf("A" to HARD), server.saved)
        }
    }

    @Test
    fun expiredSessionClearsTheReview() = runTest {
        val server = FakeFlashcardServer("A", "B")
        open(server)
        rate("A", GOOD)
        // The interceptor clears the session before the repository returns its 401.
        server.onRate = { tokens.clearToken(); http(401, ApiErrorType.UNAUTHORIZED) }
        rate("B", GOOD)
        assertEquals(FlashcardUiState(), state)
    }

    // endregion

    // region Accounts and late results

    @Test
    fun switchingAccountsStartsOver() = runTest {
        val server = FakeFlashcardServer("A", "B")
        open(server)
        rate("A", GOOD)
        val oldKey = key()
        server.due.clear(); server.due += listOf("X", "Y", "Z")
        tokens.saveToken("other-account"); settle()

        assertEquals("X", word)
        assertEquals("0/3", progress)
        assertEquals(0, state.progress.ratings)
        assertNotEquals(oldKey.ownerGeneration, state.ownerGeneration)
        viewModel.flip(oldKey)
        viewModel.rate(oldKey, GOOD); advanceUntilIdle()
        assertEquals(1, server.posts.size)
    }

    @Test
    fun lateQueueOfTheOldAccountIsDropped() = runTest {
        val server = FakeFlashcardServer("A")
        val late = CompletableDeferred<Unit>()
        server.afterPage = { withContext(NonCancellable) { late.await() } }
        open(server)
        assertEquals(ReviewPhase.Loading, phase)

        server.afterPage = {}
        server.due.clear(); server.due += "X"
        tokens.saveToken("other-account"); advanceUntilIdle()
        assertEquals("X", word)
        val before = state
        late.complete(Unit); advanceUntilIdle()
        assertEquals(before, state)
    }

    @Test
    fun lateRatingOfTheOldAccountIsDropped() = runTest {
        val server = FakeFlashcardServer("A")
        open(server)
        val late = CompletableDeferred<Unit>()
        server.onRate = { withContext(NonCancellable) { late.await() }; null }
        rate("A", GOOD)
        assertTrue(phase is ReviewPhase.Submitting)

        server.due.clear(); server.due += "X"
        tokens.saveToken("other-account"); settle()
        val before = state
        late.complete(Unit); settle()
        assertEquals(before, state)
        assertEquals("0/1", progress)
        assertTrue(confirmations.isEmpty())
    }

    // endregion

    @Test
    fun homeIsToldOnceForEverySavedRating() = runTest {
        open(FakeFlashcardServer("A", "B"))
        rate("A", GOOD)
        assertEquals(listOf(true), confirmations)
        rate("B", AGAIN)
        rate("B", GOOD)
        assertEquals(ReviewPhase.Complete, phase)
        assertEquals(listOf(true, true, true), confirmations)
        assertNull(viewModel.consumeChange())
    }

    private suspend fun TestScope.open(server: FakeFlashcardServer, pageSize: Int = 100) {
        confirmations.clear()
        tokens.saveToken("account")
        viewModel = FlashcardViewModel(tokens, GetFlashcardReviewUseCase(server), SubmitFlashcardRatingUseCase(server), pageSize)
        advanceUntilIdle()
    }

    /** Flips and rates the card on screen, which must be [id]. */
    private fun TestScope.rate(id: String, rating: FlashcardRating) {
        assertEquals(id, word)
        assertFront()
        viewModel.flip(key())
        viewModel.rate(key(), rating)
        settle()
    }

    private fun TestScope.settle() {
        advanceUntilIdle()
        viewModel.consumeChange()?.let { confirmations += it.second }
    }

    private fun assertFront() = assertFalse((phase as ReviewPhase.Reviewing).back)
    private fun key() = requireNotNull(state.cardKey)
    private fun passWords() = phase.pass?.cards?.map { it.vocabulary.id }
}
