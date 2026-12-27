package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.ViewModelStore
import com.nhom21.english_learning_app.FsrsFixtures
import com.nhom21.english_learning_app.MainDispatcherRule
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.remote.dto.MemorySimulationDto
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.FsrsSimulatedReview
import com.nhom21.english_learning_app.domain.model.MemorySimulation
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.Sm2SimulatedReview
import com.nhom21.english_learning_app.domain.model.validate
import com.nhom21.english_learning_app.domain.usecase.SimulateMemoryUseCase
import kotlin.coroutines.Continuation
import kotlin.coroutines.resume
import kotlin.coroutines.suspendCoroutine
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MemoryLabViewModelTest {
    @get:Rule val main = MainDispatcherRule()

    private val tokens = TokenManager(InMemoryPreferencesDataStore())
    private val server = LabServer()
    private val store = ViewModelStore()
    private lateinit var lab: MemoryLabViewModel
    private val state get() = lab.uiState.value

    @After fun close() = store.clear()

    @Test
    fun sliderDebouncesAndCancelsAnOlderRequest() = runTest {
        open()
        advanceUntilIdle()
        val cancelled = CompletableDeferred<Unit>()
        server.reply = { input ->
            if (input.targetRetentionPercent == 91) {
                try { awaitCancellation() } finally { cancelled.complete(Unit) }
            }
            ApiResult.Success(serverAnswer(input))
        }
        lab.changeRetention(91)
        advanceTimeBy(249)
        assertEquals(listOf(90), server.percents)
        advanceTimeBy(1)
        runCurrent()
        assertEquals(listOf(90, 91), server.percents)
        lab.changeRetention(92)
        advanceTimeBy(100)
        lab.changeRetention(93)
        advanceTimeBy(100)
        lab.changeRetention(95)
        runCurrent()
        assertTrue(cancelled.isCompleted)
        advanceTimeBy(249)
        assertEquals(listOf(90, 91), server.percents)
        advanceTimeBy(1)
        runCurrent()
        assertEquals(listOf(90, 91, 95), server.percents)
        assertEquals(95, state.activeResult?.input?.targetRetentionPercent)
    }

    @Test
    fun oldResultsCannotReplaceTheCurrentResultAndOldRowsAreHiddenWhileWaiting() = runTest {
        open()
        advanceUntilIdle()
        lateinit var finish: Continuation<ApiResult<MemorySimulation>>
        server.reply = { input ->
            if (input.targetRetentionPercent == 91 && input.reviews == MemoryLabScenario.STEADY.reviews) {
                suspendCoroutine<ApiResult<MemorySimulation>> { finish = it }
            }
            else ApiResult.Success(serverAnswer(input))
        }
        lab.changeRetention(91)
        advanceTimeBy(250)
        runCurrent()
        val old = state.result!!
        assertNull(state.activeResult)
        lab.add(FlashcardRating.GOOD)
        runCurrent()
        assertEquals(5, state.activeResult?.input?.reviews?.size)
        val newer = state.activeResult
        finish.resume(ApiResult.Success(old.simulation))
        advanceUntilIdle()
        assertEquals(newer, state.activeResult)
    }

    @Test
    fun retainedResultIsNotUsedToPopulateNewRows() = runTest {
        open()
        advanceUntilIdle()
        val old = state.result
        val pending = CompletableDeferred<Unit>()
        server.reply = { input -> pending.await(); ApiResult.Success(serverAnswer(input)) }
        lab.add(FlashcardRating.HARD)
        runCurrent()
        assertTrue(state.pending)
        assertEquals(old, state.result)
        assertNull(state.activeResult)
        pending.complete(Unit)
        advanceUntilIdle()
        assertEquals(5, state.activeResult?.simulation?.labRows()?.size)
    }

    @Test
    fun cachedInputDoesNotCallAgainAndScenariosKeepTheTarget() = runTest {
        open()
        advanceUntilIdle()
        lab.changeRetention(80)
        advanceUntilIdle()
        lab.changeRetention(90)
        advanceUntilIdle()
        lab.selectScenario(MemoryLabScenario.ABSENT)
        runCurrent()
        assertEquals(90, state.input.targetRetentionPercent)
        assertEquals(listOf(90, 80, 90), server.percents)
        lab.selectScenario(MemoryLabScenario.STEADY)
        runCurrent()
        assertEquals(listOf(90, 80, 90), server.percents)
        assertEquals(222, state.activeResult?.simulation?.labDueDays()?.fsrs)
    }

    @Test
    fun failuresKeepTheInputsAndRetryTheExactRequest() = runTest {
        server.reply = { ApiResult.Failure(FakeFlashcardServer.Offline) }
        open()
        advanceUntilIdle()
        assertEquals(ApiErrorType.NETWORK, state.error)
        assertNull(state.result)
        val requested = state.input
        server.reply = { ApiResult.Success(serverAnswer(it)) }
        lab.retry()
        advanceUntilIdle()
        assertEquals(listOf(requested, requested), server.inputs)
        assertNotNull(state.activeResult)
        val original = state.result
        server.reply = { ApiResult.Failure(FakeFlashcardServer.http(500, ApiErrorType.INTERNAL_ERROR)) }
        lab.add(FlashcardRating.GOOD)
        advanceUntilIdle()
        val firstEdit = state.input
        assertEquals(ApiErrorType.INTERNAL_ERROR, state.error)
        assertEquals(original, state.result)
        assertNull(state.activeResult)
        server.reply = { ApiResult.Success(serverAnswer(it)) }
        lab.retry()
        lab.retry()
        advanceUntilIdle()
        assertEquals(firstEdit, state.activeResult?.input)
        assertEquals(listOf(requested, requested, firstEdit, firstEdit), server.inputs)
    }

    @Test
    fun suggestionsUseTheServerAndRespectAnExplicitGapAndTheLastDay() = runTest {
        open()
        advanceUntilIdle()
        assertEquals(163, state.gap)
        lab.chooseGap(1000)
        assertEquals(365, state.nextDay)
        lab.changeRetention(95)
        advanceUntilIdle()
        assertEquals(365, state.nextDay)
        lab.add(FlashcardRating.GOOD)
        advanceUntilIdle()
        assertEquals(365, state.lastDay)
        assertEquals(0, state.gap)
        lab.chooseGap(4)
        lab.add(FlashcardRating.GOOD)
        advanceUntilIdle()
        assertEquals(listOf(365, 365), state.input.reviews.takeLast(2).map { it.day })
        lab.restart()
        assertTrue(state.input.reviews.isEmpty())
        lab.add(FlashcardRating.AGAIN)
        advanceUntilIdle()
        assertEquals(0, state.nextDay)
        assertEquals(0, state.activeResult?.simulation?.labRows()?.last()?.fsrsInterval)
        lab.add(FlashcardRating.GOOD)
        advanceUntilIdle()
        assertEquals(listOf(0, 0), state.input.reviews.map { it.day })
        assertEquals(7, state.gap)
    }

    @Test
    fun editsTurnPresetsIntoCustomAndEmptyInputsNeverReachTheServer() = runTest {
        open()
        advanceUntilIdle()
        lab.selectScenario(MemoryLabScenario.FORGETFUL)
        advanceUntilIdle()
        lab.undo()
        advanceUntilIdle()
        assertEquals(MemoryLabScenario.CUSTOM, state.scenario)
        assertEquals(MemoryLabScenario.FORGETFUL.reviews.dropLast(1), state.input.reviews)
        lab.selectScenario(MemoryLabScenario.STEADY)
        advanceUntilIdle()
        lab.selectScenario(MemoryLabScenario.CUSTOM)
        val count = server.inputs.size
        assertTrue(state.input.reviews.isEmpty())
        assertNull(state.result)
        lab.changeRetention(84)
        lab.undo()
        lab.retry()
        advanceUntilIdle()
        assertEquals(count, server.inputs.size)
        lab.add(FlashcardRating.GOOD)
        advanceUntilIdle()
        assertEquals(0, state.input.reviews.single().day)
        lab.undo()
        advanceUntilIdle()
        assertTrue(state.input.reviews.isEmpty())
        assertNull(state.result)
    }

    @Test
    fun rapidPressesStopAtTwentyAndUndoRemainsAvailable() = runTest {
        open()
        advanceUntilIdle()
        lab.selectScenario(MemoryLabScenario.CUSTOM)
        repeat(30) { lab.add(FlashcardRating.EASY) }
        advanceUntilIdle()
        assertEquals(20, state.input.reviews.size)
        assertEquals(20, state.activeResult?.input?.reviews?.size)
        assertTrue(state.input.reviews.all { it.day == 0 })
        assertFalse(state.canAdd)
        assertTrue(server.inputs.all { it.validate().isEmpty() })
        assertTrue(server.reviewWrites.isEmpty())
        lab.undo()
        advanceUntilIdle()
        assertEquals(19, state.activeResult?.input?.reviews?.size)
        assertTrue(state.canAdd)
    }

    @Test
    fun changingAccountsClearsTheCacheAndRejectsALateResult() = runTest {
        open()
        advanceUntilIdle()
        lateinit var finish: Continuation<ApiResult<MemorySimulation>>
        server.reply = { input ->
            if (input.targetRetentionPercent == 85) suspendCoroutine<ApiResult<MemorySimulation>> { finish = it }
            else ApiResult.Success(serverAnswer(input))
        }
        lab.changeRetention(84)
        advanceUntilIdle()
        lab.changeRetention(85)
        advanceTimeBy(250)
        runCurrent()
        val previous = state.input
        tokens.clearToken()
        tokens.saveToken("second-token")
        advanceUntilIdle()
        assertEquals(MemoryLabScenario.STEADY, state.scenario)
        assertEquals(90, state.input.targetRetentionPercent)
        assertEquals(listOf(90, 84, 85, 90), server.percents)
        finish.resume(ApiResult.Success(serverAnswer(previous)))
        advanceUntilIdle()
        assertEquals(90, state.activeResult?.input?.targetRetentionPercent)
        lab.changeRetention(84)
        advanceUntilIdle()
        assertEquals(listOf(90, 84, 85, 90, 84), server.percents)
    }

    @Test
    fun scenariosAndLimitsUseServerFixturesForRowsAndDates() = runTest {
        open()
        advanceUntilIdle()
        for ((percent, intervals, last) in listOf(
            Triple(90, listOf(2, 11, 46, 163), 222),
            Triple(80, listOf(8, 36, 153, 365), 424),
            Triple(95, listOf(1, 4, 19, 66), 125),
        )) {
            lab.changeRetention(percent)
            advanceUntilIdle()
            assertSchedule(intervals, listOf(1, 6, 15, 38), last, 97)
        }
        lab.changeRetention(90)
        lab.selectScenario(MemoryLabScenario.FORGETFUL)
        advanceUntilIdle()
        assertSchedule(listOf(0, 1, 2, 0, 1, 2), listOf(1, 1, 6, 1, 1, 6), 7, 11)
        assertNull(state.activeResult?.simulation?.labRows()?.get(1)?.forecast)
        lab.selectScenario(MemoryLabScenario.ABSENT)
        advanceUntilIdle()
        assertSchedule(listOf(2, 11, 89), listOf(1, 6, 15), 132, 58)
    }

    @Test
    fun outOfRangeHasNoNumericDueDay() {
        val overflow = fixture("simulate-sm2-out-of-range")
        assertTrue(overflow.labRows().drop(10).all { it.sm2 is Sm2SimulatedReview.OutOfRange })
        assertNull(overflow.labDueDays()?.sm2)
    }

    private fun assertSchedule(fsrs: List<Int>, sm2: List<Int>, nextFsrs: Int, nextSm2: Int) {
        val result = requireNotNull(state.activeResult).simulation
        assertEquals(fsrs, result.labRows().map { it.fsrsInterval })
        assertEquals(sm2, result.labRows().map { (it.sm2 as Sm2SimulatedReview.Scheduled).intervalDays })
        assertEquals(MemoryLabDueDays(nextFsrs, nextSm2), result.labDueDays())
    }

    private suspend fun open() {
        tokens.saveToken("first-token")
        lab = MemoryLabViewModel(tokens, SimulateMemoryUseCase(server))
        store.put("memory-lab", lab)
    }

    private class LabServer(private val flashcards: FakeFlashcardServer = FakeFlashcardServer()) : FlashcardRepository by flashcards {
        val inputs = mutableListOf<MemorySimulationInput>()
        val reviewWrites get() = flashcards.posts
        val percents get() = inputs.map { it.targetRetentionPercent }
        var reply: suspend (MemorySimulationInput) -> ApiResult<MemorySimulation> = { ApiResult.Success(serverAnswer(it)) }

        override suspend fun simulate(session: SessionSnapshot, input: MemorySimulationInput): ApiResult<MemorySimulation> {
            inputs += input
            return reply(input)
        }
    }

    companion object {
        private fun fixture(name: String): MemorySimulation =
            FsrsFixtures.data<MemorySimulationDto>(name).toDomain()

        private fun serverAnswer(input: MemorySimulationInput): MemorySimulation {
            val percent = input.targetRetentionPercent
            if (input.reviews == MemoryLabScenario.STEADY.reviews) {
                val steady = fixture("simulate-steady")
                val intervals = when (percent) {
                    80 -> listOf(8, 36, 153, 365)
                    95 -> listOf(1, 4, 19, 66)
                    else -> return steady.copy(targetRetention = percent / 100.0)
                }
                return steady.copy(
                    targetRetention = percent / 100.0,
                    fsrsReviews = steady.fsrsReviews.zip(intervals) { row, days ->
                        row.copy(intervalDays = days, nextReviewDay = row.day + days)
                    },
                )
            }
            if (input.reviews == MemoryLabScenario.FORGETFUL.reviews) return fixture("simulate-forgetful")
            if (input.reviews == MemoryLabScenario.ABSENT.reviews) return fixture("simulate-absent-30-days")
            val fsrs = input.reviews.mapIndexed { index, review ->
                val rating = ReviewedRating.valueOf(review.rating.name)
                val interval = if (rating == ReviewedRating.AGAIN) 0 else 7
                FsrsSimulatedReview(review.day, rating, if (index == 0) null else 0.91, 4.0, 2.5, interval, review.day + interval)
            }
            return MemorySimulation(
                percent / 100.0, fsrs, emptyList(),
                fsrs.map { Sm2SimulatedReview.Scheduled(it.day, it.rating, 2.5, 1, it.day + 1) },
            )
        }
    }
}
