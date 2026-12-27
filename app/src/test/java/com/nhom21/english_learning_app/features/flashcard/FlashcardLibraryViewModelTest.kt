package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.SavedStateHandle
import com.nhom21.english_learning_app.MainDispatcherRule
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.FlashcardWord
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.usecase.GetFlashcardReviewUseCase
import com.nhom21.english_learning_app.domain.usecase.GetWordMemoryUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitFlashcardRatingUseCase
import com.nhom21.english_learning_app.features.flashcard.FakeFlashcardServer.Companion.Offline
import com.nhom21.english_learning_app.features.flashcard.FakeFlashcardServer.Companion.word
import java.util.TimeZone
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withContext
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class FlashcardLibraryViewModelTest {
    @get:Rule val main = MainDispatcherRule()

    private val tokens = TokenManager(InMemoryPreferencesDataStore())
    private val server = FakeFlashcardServer()
    private lateinit var viewModel: FlashcardLibraryViewModel

    /** 2026-12-25 10:00 in Vietnam. */
    private var now = 1_798_167_600_000L

    private val state get() = viewModel.uiState.value
    private val ids get() = state.words.map { it.id }

    // region After a review

    @Test
    fun ratedWordsAreReadAgainExactlyOnce() = runTest {
        open(words(3))
        rateOnReviewScreen("w00" to FlashcardRating.AGAIN, "w01" to FlashcardRating.GOOD, "w00" to FlashcardRating.GOOD)
        server.library[0] = word("w00", level = MemoryLevel.STRONG, r = 1.0)
        server.listPages.clear()

        assertTrue(viewModel.onResume()); advanceUntilIdle()
        assertEquals(listOf(1), server.listPages)
        assertEquals(MemoryLevel.STRONG, state.words.first().memoryLevel)

        assertFalse(viewModel.onResume()); advanceUntilIdle()
        assertEquals(listOf(1), server.listPages)
    }

    @Test
    fun aVisitWithoutARatingReadsNothing() = runTest {
        open(words(3))
        rateOnReviewScreen()
        server.listPages.clear()
        assertFalse(viewModel.onResume()); advanceUntilIdle()
        assertEquals(emptyList<Int>(), server.listPages)
    }

    /** Another device removed it. The word memory screen found out. */
    @Test
    fun aWordThatIsGoneLeavesTheList() = runTest {
        open(words(3))
        server.library.removeAt(1)
        viewModel.markWordGone(owner())
        assertTrue(viewModel.onResume()); advanceUntilIdle()
        assertEquals(listOf("w00", "w02"), ids)
        assertFalse(viewModel.onResume())
    }

    /** The answer was lost, so nobody knows whether the server saved the rating. */
    @Test
    fun anUnconfirmedRatingAlsoCounts() = runTest {
        open(words(3))
        server.onRate = { Offline }
        rateOnReviewScreen("w00" to FlashcardRating.GOOD)
        assertTrue(viewModel.onResume())
    }

    @Test
    fun loadedPagesTopicAndSearchSurviveTheReload() = runTest {
        open(words(70, "a") + words(70, "b"))
        viewModel.topic("a"); viewModel.search("w"); advanceUntilIdle()
        repeat(2) { viewModel.append(); advanceUntilIdle() }
        assertEquals(60, state.words.size)
        val before = ids
        server.library[45] = server.library[45].copy(memoryLevel = MemoryLevel.STRONG, retrievability = 1.0)
        reviewed()
        server.listPages.clear()

        viewModel.onResume(); advanceUntilIdle()
        assertEquals(listOf(1, 2, 3), server.listPages)
        assertEquals(before, ids)
        assertEquals(MemoryLevel.STRONG, state.words[45].memoryLevel)
        assertEquals("a", state.topicId)
        assertEquals("w", state.query)
        assertEquals(3, state.page)
        assertTrue(state.hasMore)

        viewModel.append(); advanceUntilIdle()
        assertEquals(70, state.words.size)
        assertFalse(state.hasMore)
    }

    @Test
    fun oldWordsStayOnScreenUntilTheWholeAnswerIsReady() = runTest {
        open(words(50))
        viewModel.append(); advanceUntilIdle()
        val before = state.words
        val gate = CompletableDeferred<Unit>()
        server.library.replaceAll { it.copy(retrievability = 1.0) }
        server.onList = { page -> if (page == 2) gate.await(); null }
        reviewed()

        viewModel.onResume(); advanceUntilIdle()
        assertEquals(before, state.words)
        assertTrue(state.refreshing)
        assertFalse(state.loading)

        gate.complete(Unit); advanceUntilIdle()
        assertTrue(state.words.size == 40 && state.words.all { it.retrievability == 1.0 })
        assertFalse(state.refreshing)
    }

    @Test
    fun aRemovedWordDisappearsEvenWhenItsPageDoes() = runTest {
        open(words(41))
        repeat(2) { viewModel.append(); advanceUntilIdle() }
        assertEquals(41, state.words.size)
        server.library.removeAt(3)
        reviewed()
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(server.library.map { it.id }, ids)
        assertEquals(40, state.total)
        assertEquals(2, state.page)
        assertFalse(state.hasMore)
    }

    @Test
    fun removingTheLastWordShowsTheEmptyLibrary() = runTest {
        open(words(1))
        server.library.clear()
        reviewed()
        viewModel.onResume(); advanceUntilIdle()
        assertTrue(state.empty)
    }

    @Test
    fun aFailedReloadKeepsTheListAndCanBeRetried() = runTest {
        open(words(50))
        viewModel.append(); advanceUntilIdle()
        val before = state.words
        server.onList = { page -> if (page == 2) Offline else null }
        reviewed()
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(before, state.words)
        assertEquals(ApiErrorType.NETWORK, state.refreshError)
        assertNull(state.error)

        server.onList = { null }
        server.library.replaceAll { it.copy(retrievability = 1.0) }
        viewModel.refresh(); advanceUntilIdle()
        assertNull(state.refreshError)
        assertTrue(state.words.size == 40 && state.words.all { it.retrievability == 1.0 })
    }

    @Test
    fun aFailedReloadIsTriedAgainOnTheNextVisit() = runTest {
        open(words(3))
        server.onList = { Offline }
        reviewed()
        viewModel.onResume(); advanceUntilIdle()
        server.onList = { null }
        assertTrue(viewModel.onResume()); advanceUntilIdle()
        assertNull(state.refreshError)
        assertFalse(viewModel.onResume())
    }

    /** A page that no longer matches the ones before it must not be mixed into the list. */
    @Test
    fun aLibraryThatChangesDuringTheReloadIsNotMixed() = runTest {
        open(words(50))
        viewModel.append(); advanceUntilIdle()
        val before = state.words
        server.afterList = { page -> if (page == 1) server.library.removeAt(0) }
        reviewed()
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(before, state.words)
        assertEquals(ApiErrorType.UNKNOWN, state.refreshError)
    }

    /** The first answer was on its way when the word was rated, so it is already outdated. */
    @Test
    fun aLoadStartedBeforeTheRatingIsReplaced() = runTest {
        val gate = CompletableDeferred<Unit>()
        server.afterList = { gate.await() }
        open(listOf(word("w00")))
        assertTrue(state.loading)
        server.library[0] = word("w00", level = MemoryLevel.STRONG, r = 1.0)
        server.afterList = {}
        reviewed()
        viewModel.onResume(); advanceUntilIdle()
        gate.complete(Unit); advanceUntilIdle()
        assertEquals(MemoryLevel.STRONG, state.words.single().memoryLevel)
        assertFalse(viewModel.onResume())
    }

    // endregion

    // region A new day

    @Test
    fun aNewVietnameseDayReloadsOnce() = runTest {
        open(words(3))
        server.listPages.clear()
        now += 13 * HOUR // 23:00
        assertFalse(viewModel.onResume())
        now += HOUR // 00:00 the next day
        assertTrue(viewModel.onResume()); advanceUntilIdle()
        assertFalse(viewModel.onResume()); advanceUntilIdle()
        assertEquals(listOf(1), server.listPages)
    }

    @Test
    fun theDeviceTimeZoneDoesNotMatter() = runTest {
        val original = TimeZone.getDefault()
        try {
            for (zone in listOf("America/Los_Angeles", "UTC", "Pacific/Kiritimati")) {
                TimeZone.setDefault(TimeZone.getTimeZone(zone))
                now = 1_798_167_600_000L
                open(words(3))
                // Midnight in Vietnam is 09:00, 17:00 and 07:00 in these zones.
                now += 14 * HOUR - 60_000
                assertFalse(zone, viewModel.onResume())
                now += 60_000
                assertTrue(zone, viewModel.onResume())
            }
        } finally {
            TimeZone.setDefault(original)
        }
    }

    // endregion

    // region Late answers

    @Test
    fun aReloadOfTheOldAccountIsDropped() = runTest {
        open(words(3))
        val late = CompletableDeferred<Unit>()
        server.afterList = { withContext(NonCancellable) { late.await() } }
        reviewed()
        viewModel.onResume(); advanceUntilIdle()

        server.afterList = {}
        server.library.clear(); server.library += word("other")
        tokens.saveToken("other-account"); advanceUntilIdle()
        assertEquals(listOf("other"), ids)
        val before = state
        late.complete(Unit); advanceUntilIdle()
        assertEquals(before, state)
    }

    @Test
    fun aRatingOfTheOldAccountDoesNotReloadTheNewOne() = runTest {
        open(words(3))
        val old = owner()
        tokens.saveToken("other-account"); advanceUntilIdle()
        viewModel.markReviewed(old)
        assertFalse(viewModel.onResume())
    }

    @Test
    fun aReloadForTheOldTopicOrSearchIsDropped() = runTest {
        for (change in listOf<(FlashcardLibraryViewModel) -> Unit>({ it.topic("b") }, { it.search("b-") })) {
            server.library.clear()
            open(words(3, "a") + word("b-1", "b"))
            val late = CompletableDeferred<Unit>()
            server.afterList = { withContext(NonCancellable) { late.await() } }
            reviewed()
            viewModel.onResume(); advanceUntilIdle()
            server.afterList = {}
            change(viewModel); advanceUntilIdle()
            assertEquals(listOf("b-1"), ids)
            val before = state
            late.complete(Unit); advanceUntilIdle()
            assertEquals(before, state)
            viewModel.clearFilters(); advanceUntilIdle()
        }
    }

    // endregion

    private fun words(count: Int, topic: String = "topic") =
        List(count) { word((if (topic == "topic") "" else "$topic-") + "w%02d".format(it), topic) }

    private suspend fun TestScope.open(words: List<FlashcardWord>) {
        server.library.clear(); server.library += words
        tokens.saveToken("account")
        viewModel = FlashcardLibraryViewModel(server, tokens, SavedStateHandle(), now = { now })
        // The screen resumes before the first answer arrives.
        viewModel.onResume()
        advanceUntilIdle()
    }

    private suspend fun owner() = requireNotNull(tokens.registration.first().session).generation
    private suspend fun reviewed() = viewModel.markReviewed(owner())

    /** The real review screen state, reported the way FlashcardReviewRoute and AppNavHost do. */
    private fun TestScope.rateOnReviewScreen(vararg ratings: Pair<String, FlashcardRating>) {
        server.due.clear(); server.due += ratings.map { it.first }.distinct()
        val review = FlashcardViewModel(tokens, GetFlashcardReviewUseCase(server), SubmitFlashcardRatingUseCase(server),
            GetWordMemoryUseCase(server), 100)
        advanceUntilIdle()
        for ((id, rating) in ratings) {
            assertEquals(id, review.uiState.value.phase.pass?.card?.vocabulary?.id)
            val key = requireNotNull(review.uiState.value.cardKey)
            review.flip(key); review.rate(key, rating); advanceUntilIdle()
            review.consumeChange()?.let { (owner, _) -> viewModel.markReviewed(owner) }
        }
    }

    private companion object { const val HOUR = 60 * 60 * 1000L }
}
