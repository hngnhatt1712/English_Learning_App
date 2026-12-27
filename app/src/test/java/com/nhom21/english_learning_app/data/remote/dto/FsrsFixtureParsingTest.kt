package com.nhom21.english_learning_app.data.remote.dto

import com.nhom21.english_learning_app.FsrsFixtures.data
import com.nhom21.english_learning_app.core.network.PaginatedData
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.domain.model.IntervalPreview
import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemorySimulation
import com.nhom21.english_learning_app.domain.model.MemoryState
import com.nhom21.english_learning_app.domain.model.ReviewHistoryItem
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.Sm2SimulatedReview
import com.nhom21.english_learning_app.domain.model.Streak
import com.nhom21.english_learning_app.domain.model.VocabularyStatus
import com.nhom21.english_learning_app.domain.model.needsReviewToday
import com.nhom21.english_learning_app.domain.model.retrievabilityPercent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** From the JSON of a real server to domain models, for all twelve fixtures. */
class FsrsFixtureParsingTest {

    @Test
    fun libraryHasAllFourLevelsAndNoIntervalForUnreviewedWords() {
        val words = data<PaginatedData<FlashcardLibraryItemDto>>("library-four-levels").items.map { it.toDomain() }

        assertEquals(listOf("sister", "age", "family", "home", "baby", "name", "brother"), words.map { it.word })
        assertEquals(
            listOf(MemoryLevel.NOT_REVIEWED, MemoryLevel.STRONG, MemoryLevel.FORGETTING, MemoryLevel.FAIR,
                MemoryLevel.FORGETTING, MemoryLevel.STRONG, MemoryLevel.NOT_REVIEWED),
            words.map { it.memoryLevel },
        )
        assertEquals(listOf(null, 2, 2, 11, 0, 1, null), words.map { it.intervalDays })
        assertEquals(listOf(null, 1.0, 0.685, 0.8998, 1.0, 0.9167, null), words.map { it.retrievability })
        assertEquals(listOf("baby"), words.filter { needsReviewToday(it.memoryLevel, it.intervalDays) }.map { it.word })
        assertEquals("/ˈsɪs.tər/", words.first().phonetic)
        assertEquals(VocabularyStatus.REVIEW, words[3].status)
        assertEquals("2026-12-23T17:00:00Z", words[3].nextReviewAt)
    }

    @Test
    fun reviewQueueHasPreviewsForNewReviewedAndForgottenCards() {
        val page = data<PaginatedData<FlashcardDto>>("review-queue")
        val cards = page.items.map { it.toDomain() }

        assertEquals(6, page.total)
        assertEquals(listOf("family", "name", "home", "baby", "brother", "sister"), cards.map { it.vocabulary.word })
        assertEquals(
            listOf(IntervalPreview(0, 22, 35, 64), IntervalPreview(0, 3, 5, 7), IntervalPreview(0, 32, 46, 77),
                IntervalPreview(0, 1, 1, 1), IntervalPreview(0, 1, 2, 8), IntervalPreview(0, 1, 2, 8)),
            cards.map { it.intervalPreview },
        )
        assertEquals(listOf(0.685, 0.9167, 0.8998, 1.0, null, null), cards.map { it.retrievability })
        assertEquals(
            listOf(MemoryLevel.FORGETTING, MemoryLevel.STRONG, MemoryLevel.FAIR, MemoryLevel.FORGETTING,
                MemoryLevel.NOT_REVIEWED, MemoryLevel.NOT_REVIEWED),
            cards.map { it.memoryLevel },
        )
        assertEquals(listOf("baby"), cards.filter { needsReviewToday(it.memoryLevel, it.intervalDays) }
            .map { it.vocabulary.word })
    }

    @Test
    fun ratingGoodReturnsTheStateAfterTheRating() {
        val receipt = data<FlashcardReviewResultDto>("review-good").toDomain()

        assertEquals(MemoryState(2.31, 2.12, 1.0), receipt.memory)
        assertEquals(MemoryLevel.STRONG, receipt.memoryLevel)
        assertEquals(2, receipt.intervalDays)
        assertEquals(1, receipt.repetitionCount)
    }

    @Test
    fun ratingAgainIsForgettingAtFullRetrievability() {
        val receipt = data<FlashcardReviewResultDto>("review-again").toDomain()

        assertEquals(MemoryState(0.1, 8.8, 1.0), receipt.memory)
        assertEquals(MemoryLevel.FORGETTING, receipt.memoryLevel)
        assertTrue(needsReviewToday(receipt.memoryLevel, receipt.intervalDays))
        assertEquals("2026-12-23T17:00:00Z", receipt.nextReviewAt)
    }

    @Test
    fun ratingWithSm2HasNoMemoryButKeepsTheOldFields() {
        val receipt = data<FlashcardReviewResultDto>("review-sm2").toDomain()

        assertNull(receipt.memory)
        assertNull(receipt.memoryLevel)
        assertEquals("00000000-0000-4000-8000-000000000003", receipt.vocabularyId)
        assertEquals(VocabularyStatus.LEARNING, receipt.status)
        assertEquals(1, receipt.repetitionCount)
        assertEquals(1, receipt.intervalDays)
        assertEquals(2.5, receipt.easeFactor, 0.0)
        assertEquals("2026-12-24T17:00:00Z", receipt.nextReviewAt)
        assertEquals(Streak(1, "2026-12-24", true), receipt.streak)
    }

    @Test
    fun reviewedWordHasStateCurveAndHistoryInServerOrder() {
        val memory = data<FlashcardMemoryDto>("memory-reviewed").toDomain()

        assertEquals("00000000-0000-4000-8000-000000000006", memory.vocabularyId)
        assertEquals("home", memory.word)
        assertEquals("nhà, tổ ấm", memory.meaning)
        assertEquals(0.9, memory.targetRetention, 0.0)
        assertEquals(MemoryState(10.96, 2.11, 0.8998), memory.memory)
        assertEquals(MemoryLevel.FAIR, memory.memoryLevel)
        assertEquals("2026-12-13T00:12:34Z", memory.lastReviewedAt)
        assertEquals("2026-12-23T17:00:00Z", memory.nextReviewAt)
        assertEquals(11, memory.elapsedDays)
        assertEquals(11, memory.intervalDays)
        assertFalse(needsReviewToday(memory.memoryLevel, memory.intervalDays))
        assertEquals(89, retrievabilityPercent(memory.memory!!.retrievability!!))
        assertEquals((0..22).toList(), memory.curve.map { it.day })
        assertEquals(MemoryCurvePoint(11, 0.8998), memory.curve[11])
        assertEquals(MemoryCurvePoint(22, 0.8456), memory.curve.last())
        assertEquals(
            listOf(
                ReviewHistoryItem("2026-12-13T00:12:34Z", ReviewedRating.GOOD, 2, 0.9095, 11),
                ReviewHistoryItem("2026-12-11T00:12:33Z", ReviewedRating.GOOD, null, null, 2),
            ),
            memory.history,
        )
    }

    @Test
    fun justForgottenWordIsDueAgainToday() {
        val memory = data<FlashcardMemoryDto>("memory-just-forgotten").toDomain()

        assertEquals(MemoryLevel.FORGETTING, memory.memoryLevel)
        assertEquals(0, memory.intervalDays)
        assertEquals(0, memory.elapsedDays)
        assertTrue(needsReviewToday(memory.memoryLevel, memory.intervalDays))
        assertEquals(MemoryState(0.1, 8.8, 1.0), memory.memory)
        assertEquals(15, memory.curve.size)
        assertEquals(MemoryCurvePoint(0, 1.0), memory.curve.first())
        assertEquals(MemoryCurvePoint(14, 0.4647), memory.curve.last())
        assertEquals(listOf(ReviewedRating.AGAIN, ReviewedRating.GOOD, ReviewedRating.AGAIN), memory.history.map { it.rating })
        assertEquals(listOf(1.0, 1.0, null), memory.history.map { it.predictedRetrievability })
        assertEquals(listOf(0, 0, null), memory.history.map { it.elapsedDays })
        assertEquals(listOf(0, 1, 0), memory.history.map { it.intervalDays })
    }

    @Test
    fun unreviewedWordHasLevelButNoState() {
        val memory = data<FlashcardMemoryDto>("memory-not-reviewed").toDomain()

        assertNull(memory.memory)
        assertEquals(MemoryLevel.NOT_REVIEWED, memory.memoryLevel)
        assertNull(memory.lastReviewedAt)
        assertEquals("2026-12-24T00:12:32Z", memory.nextReviewAt)
        assertNull(memory.elapsedDays)
        assertNull(memory.intervalDays)
        assertTrue(memory.curve.isEmpty())
        assertTrue(memory.history.isEmpty())
    }

    @Test
    fun steadySimulation() {
        val result = simulation("simulate-steady")

        assertEquals(0.9, result.targetRetention, 0.0)
        assertEquals(listOf(0, 2, 13, 59), result.fsrsReviews.map { it.day })
        assertEquals(listOf(2, 11, 46, 163), result.fsrsReviews.map { it.intervalDays })
        assertEquals(listOf(2, 13, 59, 222), result.fsrsReviews.map { it.nextReviewDay })
        assertEquals(listOf(null, 0.9095, 0.8998, 0.9004), result.fsrsReviews.map { it.predictedRetrievability })
        assertEquals(listOf(2.31, 10.96, 46.28, 162.86), result.fsrsReviews.map { it.stability })
        assertEquals(listOf(2.12, 2.11, 2.1, 2.1), result.fsrsReviews.map { it.difficulty })
        assertEquals(listOf(1, 6, 15, 38), result.sm2Intervals())
        assertEquals(Sm2SimulatedReview.Scheduled(59, ReviewedRating.GOOD, 2.5, 38, 97), result.sm2Reviews.last())
        assertEquals(listOf(3, 12, 31, 31), result.fsrsSegments.map { it.points.size })
        assertEquals(listOf(0 to 2, 2 to 13, 13 to 59, 59 to 385), result.fsrsSegments.map { it.startDay to it.endDay })
        result.fsrsSegments.forEach {
            assertEquals(MemoryCurvePoint(it.startDay, 1.0), it.points.first())
            assertEquals(it.endDay, it.points.last().day)
        }
        assertEquals(0.8458, result.fsrsSegments.last().points.last().retrievability!!, 0.0)
    }

    @Test
    fun forgetfulSimulationKeepsSameDayReviewsInOrder() {
        val result = simulation("simulate-forgetful")

        assertEquals(listOf(0, 0, 1, 3, 3, 5), result.fsrsReviews.map { it.day })
        val ratings = with(ReviewedRating.GOOD) { listOf(ReviewedRating.AGAIN, this, this, ReviewedRating.AGAIN, this, this) }
        assertEquals(ratings, result.fsrsReviews.map { it.rating })
        assertEquals(ratings, result.sm2Reviews.map { it.rating })
        assertEquals(listOf(0, 1, 2, 0, 1, 2), result.fsrsReviews.map { it.intervalDays })
        assertEquals(listOf(1, 1, 6, 1, 1, 6), result.sm2Intervals())
        assertEquals(listOf(2, 3, 3, 15), result.fsrsSegments.map { it.points.size })
    }

    @Test
    fun thirtyDaysAbsentSimulation() {
        val result = simulation("simulate-absent-30-days")

        assertEquals(listOf(2, 11, 89), result.fsrsReviews.map { it.intervalDays })
        assertEquals(listOf(1, 6, 15), result.sm2Intervals())
        assertEquals(0.7886, result.fsrsReviews.last().predictedRetrievability!!, 0.0)
        assertEquals(listOf(3, 31, 31), result.fsrsSegments.map { it.points.size })
    }

    @Test
    fun sm2IsOutOfRangeFromTheEleventhEasyWhileFsrsIsComplete() {
        val result = simulation("simulate-sm2-out-of-range")

        assertEquals(20, result.sm2Reviews.size)
        assertEquals(10, result.sm2Reviews.indexOfFirst { it is Sm2SimulatedReview.OutOfRange })
        assertEquals(Sm2SimulatedReview.Scheduled(0, ReviewedRating.EASY, 4.0, 703_152, 703_152), result.sm2Reviews[9])
        assertEquals(List(10) { Sm2SimulatedReview.OutOfRange(0, ReviewedRating.EASY) }, result.sm2Reviews.drop(10))
        assertEquals(
            listOf(8, 13, 20, 30, 43, 60, 83, 113, 149, 194, 248, 312) + List(8) { 365 },
            result.fsrsReviews.map { it.intervalDays },
        )
        assertEquals(1222.44, result.fsrsReviews.last().stability, 0.0)
        assertEquals(31, result.fsrsSegments.single().points.size)
    }

    private fun simulation(name: String): MemorySimulation = data<MemorySimulationDto>(name).toDomain()

    private fun MemorySimulation.sm2Intervals() = sm2Reviews.map { (it as Sm2SimulatedReview.Scheduled).intervalDays }
}
