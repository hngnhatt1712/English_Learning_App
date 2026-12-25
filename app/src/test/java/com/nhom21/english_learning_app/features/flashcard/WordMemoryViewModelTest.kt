package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModelStore
import com.nhom21.english_learning_app.FsrsFixtures
import com.nhom21.english_learning_app.MainDispatcherRule
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.remote.dto.FlashcardMemoryDto
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.domain.usecase.GetWordMemoryUseCase
import com.nhom21.english_learning_app.features.flashcard.FakeFlashcardServer.Companion.Offline
import com.nhom21.english_learning_app.features.flashcard.FakeFlashcardServer.Companion.http
import java.util.TimeZone
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withContext
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class WordMemoryViewModelTest {
    @get:Rule val main = MainDispatcherRule()

    private val tokens = TokenManager(InMemoryPreferencesDataStore())
    private val server = FakeFlashcardServer().apply {
        memories[HOME] = fixture("memory-reviewed")
        memories[BABY] = fixture("memory-just-forgotten")
    }
    private lateinit var viewModel: WordMemoryViewModel

    /** 2026-12-25 10:00 in Vietnam. */
    private var now = 1_798_167_600_000L

    private val state get() = viewModel.uiState.value
    private val word get() = (state.content as WordMemoryContent.Ready).details.word

    @Test
    fun theWordIsReadOnce() = runTest {
        create(HOME)
        assertEquals(WordMemoryContent.Loading, state.content)
        viewModel.onResume(); advanceUntilIdle()
        assertEquals("home", word)
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(listOf(HOME), server.memoryReads)
    }

    // region Errors

    @Test
    fun aFailedFirstLoadCanBeRetried() = runTest {
        for ((failure, type) in listOf(Offline to ApiErrorType.NETWORK, http(500, ApiErrorType.INTERNAL_ERROR) to ApiErrorType.INTERNAL_ERROR)) {
            server.onMemory = { failure }
            open(HOME)
            assertEquals(WordMemoryContent.Error(type), state.content)
            server.onMemory = { null }
            viewModel.load()
            assertEquals(WordMemoryContent.Loading, state.content)
            advanceUntilIdle()
            assertEquals("home", word)
        }
    }

    @Test
    fun aDoubleRetryAsksOnce() = runTest {
        server.onMemory = { Offline }
        open(HOME)
        server.memoryReads.clear()
        viewModel.load(); viewModel.load(); advanceUntilIdle()
        assertEquals(1, server.memoryReads.size)
    }

    @Test
    fun aRemovedWordIsReportedForThisAccount() = runTest {
        open(GONE)
        assertEquals(WordMemoryContent.NotFound(owner()), state.content)
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(1, server.memoryReads.size)
    }

    /** The server would answer 422, and asking again could never help. */
    @Test
    fun anUnusableIdNeverReachesTheServer() = runTest {
        for (id in listOf(null, "", "home", "1-1-1-1-1", "../profile")) {
            open(id)
            assertEquals(id, WordMemoryContent.NotFound(owner = null), state.content)
            viewModel.load(); viewModel.onResume(); advanceUntilIdle()
        }
        assertTrue(server.memoryReads.isEmpty())
    }

    // endregion

    // region Reading again

    @Test
    fun aNewVietnameseDayReplacesTheContentWithoutASkeleton() = runTest {
        open(HOME)
        val before = state
        now += 14 * HOUR - 1
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(1, server.memoryReads.size)

        server.memories[HOME] = fixture("memory-reviewed").copy(elapsedDays = 12)
        val gate = CompletableDeferred<Unit>()
        server.onMemory = { gate.await(); null }
        now += 1
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(before, state)
        gate.complete(Unit); advanceUntilIdle()
        assertEquals(ReviewSchedule.Overdue(1), (state.content as WordMemoryContent.Ready).details.schedule)
        assertEquals(2, server.memoryReads.size)
    }

    @Test
    fun theDeviceTimeZoneDoesNotMatter() = runTest {
        val original = TimeZone.getDefault()
        try {
            for (zone in listOf("America/New_York", "Asia/Tokyo", "UTC")) {
                TimeZone.setDefault(TimeZone.getTimeZone(zone))
                now = 1_798_167_600_000L
                open(HOME)
                server.memoryReads.clear()
                now += 14 * HOUR - 1
                viewModel.onResume(); advanceUntilIdle()
                assertEquals(zone, 0, server.memoryReads.size)
                now += 1
                viewModel.onResume(); advanceUntilIdle()
                assertEquals(zone, 1, server.memoryReads.size)
            }
        } finally {
            TimeZone.setDefault(original)
        }
    }

    @Test
    fun aFailedRefreshKeepsTheContentAndIsTriedAgain() = runTest {
        open(HOME)
        val before = state.content
        server.onMemory = { Offline }
        now += 24 * HOUR
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(WordMemoryUiState(before, ApiErrorType.NETWORK), state)

        server.onMemory = { null }
        viewModel.onResume()
        assertEquals("the notice leaves with the new attempt", WordMemoryUiState(before), state)
        advanceUntilIdle()
        assertEquals(WordMemoryUiState(before), state)
    }

    @Test
    fun aWordRemovedMeanwhileReplacesTheContent() = runTest {
        open(HOME)
        server.memories.clear()
        now += 24 * HOUR
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(WordMemoryContent.NotFound(owner()), state.content)
    }

    /** Asked before midnight, answered after it: already one day old. */
    @Test
    fun anAnswerFromBeforeMidnightIsReplaced() = runTest {
        val gate = CompletableDeferred<Unit>()
        server.afterMemory = { withContext(NonCancellable) { gate.await() } }
        open(HOME)
        server.afterMemory = {}
        server.memories[HOME] = fixture("memory-reviewed").copy(elapsedDays = 12)
        now += 24 * HOUR
        viewModel.onResume(); advanceUntilIdle()
        assertEquals(ReviewSchedule.Overdue(1), (state.content as WordMemoryContent.Ready).details.schedule)
    }

    // endregion

    // region Other words, other accounts

    @Test
    fun everyScreenKeepsItsOwnWord() = runTest {
        val gate = CompletableDeferred<Unit>()
        server.afterMemory = { gate.await() }
        open(HOME)
        val home = viewModel
        server.afterMemory = {}
        open(BABY)
        assertEquals("baby", word)
        gate.complete(Unit); advanceUntilIdle()
        assertEquals("baby", word)
        assertEquals("home", (home.uiState.value.content as WordMemoryContent.Ready).details.word)
    }

    /** The old answer arrives while the new account is still waiting for its own. */
    @Test
    fun aLateAnswerForTheOldAccountIsDropped() = runTest {
        val late = CompletableDeferred<Unit>()
        server.afterMemory = { withContext(NonCancellable) { late.await() } }
        open(HOME)
        server.afterMemory = { awaitCancellation() }
        tokens.saveToken("other-account"); advanceUntilIdle()
        assertEquals(2, server.memoryReads.size)
        late.complete(Unit); advanceUntilIdle()
        assertEquals(WordMemoryUiState(), state)
    }

    @Test
    fun theOldAccountsWordDisappearsAtOnce() = runTest {
        open(HOME)
        server.memories.clear()
        tokens.saveToken("other-account"); advanceUntilIdle()
        assertEquals(WordMemoryContent.NotFound(owner()), state.content)
        tokens.clearToken(); advanceUntilIdle()
        assertEquals(WordMemoryUiState(), state)
    }

    @Test
    fun leavingTheScreenCancelsTheRequest() = runTest {
        var cancelled = false
        server.afterMemory = { try { awaitCancellation() } finally { cancelled = true } }
        open(HOME)
        ViewModelStore().apply { put("word", viewModel) }.clear()
        advanceUntilIdle()
        assertTrue(cancelled)
        assertEquals(WordMemoryUiState(), state)
    }

    // endregion

    @Test
    fun nothingOfAForgottenWordSaysHundredPercent() = runTest {
        open(BABY)
        val details = (state.content as WordMemoryContent.Ready).details
        assertEquals(MemoryGuess.ReviewToday, details.guess)
        assertNull(details.chart!!.today!!.percent)
        assertTrue(details.history.none { it.predictedPercent == 100 })
    }

    private suspend fun TestScope.open(id: String?) {
        create(id)
        // The screen resumes before the first answer arrives.
        viewModel.onResume()
        advanceUntilIdle()
    }

    private suspend fun create(id: String?) {
        if (tokens.snapshot().session == null) tokens.saveToken("account")
        viewModel = WordMemoryViewModel(SavedStateHandle(mapOf("vocabularyId" to id)), tokens, GetWordMemoryUseCase(server), now = { now })
    }

    private suspend fun owner() = requireNotNull(tokens.registration.first().session).generation

    private companion object {
        const val HOUR = 60 * 60 * 1000L
        const val HOME = "00000000-0000-4000-8000-000000000006"
        const val BABY = "00000000-0000-4000-8000-000000000002"
        const val GONE = "00000000-0000-4000-8000-000000000099"
        fun fixture(name: String) = FsrsFixtures.data<FlashcardMemoryDto>(name).toDomain()
    }
}
