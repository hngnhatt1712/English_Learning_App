package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.FsrsFixtures
import com.nhom21.english_learning_app.data.remote.dto.FlashcardMemoryDto
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import com.nhom21.english_learning_app.domain.model.MemoryDisplay
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemoryStrength
import com.nhom21.english_learning_app.domain.model.ReviewInterval
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.WordMemory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** From real server answers to what the screen shows. */
class WordMemoryDetailsTest {
    // region Schedule

    @Test
    fun remainingAndOverdueDaysComeFromTheServerNumbers() {
        fun schedule(elapsed: Int?, interval: Int?) = ReviewSchedule.of(elapsed, interval, "2026-12-30T17:00:00Z")
        assertEquals(ReviewSchedule.In(6, "2026-12-30T17:00:00Z"), schedule(5, 11))
        assertEquals(ReviewSchedule.In(1, "2026-12-30T17:00:00Z"), schedule(0, 1))
        assertEquals(ReviewSchedule.Today, schedule(11, 11))
        assertEquals(ReviewSchedule.Overdue(18), schedule(20, 2))
        assertEquals(ReviewSchedule.AgainToday, schedule(0, 0))
        assertEquals("still due the day after it was forgotten", ReviewSchedule.AgainToday, schedule(1, 0))
        assertNull(schedule(null, 11))
        assertNull(schedule(5, null))
    }

    // endregion

    // region Fixtures

    @Test
    fun aReviewedWordDueToday() {
        val details = fixture("memory-reviewed").toDetails()
        assertEquals("home", details.word)
        assertEquals("nhà, tổ ấm", details.meaning)
        assertEquals(MemoryDisplay.Level(MemoryStrength.FAIR, 89), details.display)
        assertEquals(MemoryGuess.Percent(89, due = true), details.guess)
        assertEquals(ReviewSchedule.Today, details.schedule)
        assertEquals(11, details.stabilityDays)
        assertEquals(2.11, details.difficulty!!, 0.0)

        val chart = requireNotNull(details.chart)
        assertEquals((0..22).toList(), chart.curve.map { it.day })
        assertEquals(WordMemoryChart.Today(11, 0.8998, 89), chart.today)
        assertEquals(11, chart.dueDay)
        assertEquals(0.9, chart.targetRetention, 0.0)

        assertEquals(listOf(
            MemoryHistoryEntry("2026-12-13T00:12:34Z", ReviewedRating.GOOD, 90, ReviewInterval.of(11)),
            MemoryHistoryEntry("2026-12-11T00:12:33Z", ReviewedRating.GOOD, null, ReviewInterval.of(2)),
        ), details.history)
    }

    @Test
    fun anUnreviewedWordInvitesToTheFirstReview() {
        val details = fixture("memory-not-reviewed").toDetails()
        assertEquals(MemoryGuess.FirstReview, details.guess)
        assertEquals(MemoryDisplay.NotReviewed, details.display)
        assertNull(details.schedule)
        assertNull(details.chart)
        assertNull(details.stabilityDays)
        assertTrue(details.history.isEmpty())
    }

    /** The server says 1.0, because the last review was today. Nothing the learner sees may repeat that. */
    @Test
    fun aJustForgottenWordNeverShowsAPercentage() {
        val memory = fixture("memory-just-forgotten")
        assertEquals(1.0, memory.memory!!.retrievability!!, 0.0)
        val details = memory.toDetails()
        assertEquals(MemoryDisplay.ReviewToday, details.display)
        assertEquals(MemoryGuess.ReviewToday, details.guess)
        assertEquals(ReviewSchedule.AgainToday, details.schedule)
        assertEquals(WordMemoryChart.Today(0, 1.0, percent = null), details.chart!!.today)
        assertNull("one label is enough", details.chart.dueDay)
        assertEquals("stability below one day", 0, details.stabilityDays)
        assertEquals(listOf(null, null, null), details.history.map { it.predictedPercent })
        assertEquals(listOf(ReviewInterval.of(0), ReviewInterval.of(1), ReviewInterval.of(0)), details.history.map { it.next })
    }

    // endregion

    // region Variants of a real answer

    @Test
    fun aForgottenWordStaysWithoutAPercentageTheNextDay() {
        val details = fixture("memory-just-forgotten").let {
            it.copy(elapsedDays = 1, memory = it.memory!!.copy(retrievability = 0.6889))
        }.toDetails()
        assertEquals(MemoryGuess.ReviewToday, details.guess)
        assertEquals(WordMemoryChart.Today(1, 0.6889, percent = null), details.chart!!.today)
    }

    /** A level this version does not know must not bring the percentage back. */
    @Test
    fun aForgottenWordWithAnUnknownLevelStaysWithoutAPercentage() {
        val details = fixture("memory-just-forgotten").copy(memoryLevel = MemoryLevel.UNKNOWN).toDetails()
        assertNull(details.display)
        assertEquals(MemoryGuess.ReviewToday, details.guess)
        assertNull(details.chart!!.today!!.percent)
    }

    @Test
    fun aWordThatIsNotDueYet() {
        val details = notDue().toDetails()
        assertEquals(MemoryGuess.Percent(94, due = false), details.guess)
        assertEquals(ReviewSchedule.In(6, "2026-12-30T17:00:00Z"), details.schedule)
        assertEquals(WordMemoryChart.Today(5, 0.9446, 94), details.chart!!.today)
    }

    @Test
    fun anOverdueWord() {
        val details = notDue().copy(elapsedDays = 20, intervalDays = 2).toDetails()
        assertEquals(ReviewSchedule.Overdue(18), details.schedule)
        assertEquals(true, (details.guess as MemoryGuess.Percent).due)
    }

    /** SM-2: no memory, no level, no curve, but the plan and the history are still there. */
    @Test
    fun withoutMemoryDataThePlanAndTheHistoryRemain() {
        val details = notDue().copy(memory = null, memoryLevel = null, curve = emptyList()).toDetails()
        assertEquals(MemoryGuess.Unavailable, details.guess)
        assertNull(details.display)
        assertNull(details.chart)
        assertNull(details.stabilityDays)
        assertNull(details.difficulty)
        assertEquals(ReviewSchedule.In(6, "2026-12-30T17:00:00Z"), details.schedule)
        assertEquals(2, details.history.size)
    }

    @Test
    fun aLevelWithoutAUsablePercentageIsStillShown() {
        val details = notDue().let { it.copy(memory = it.memory!!.copy(retrievability = null)) }.toDetails()
        assertEquals(MemoryDisplay.Level(MemoryStrength.FAIR, null), details.display)
        assertNull(details.guess)
        assertNotNull(details.chart)
        assertNull(details.chart!!.today)
    }

    @Test
    fun aCurveNeedsTwoUsablePoints() {
        val one = listOf(MemoryCurvePoint(0, 1.0), MemoryCurvePoint(1, null), MemoryCurvePoint(2, null))
        assertNull(notDue().copy(curve = one).toDetails().chart)
        assertNotNull(notDue().copy(curve = one + MemoryCurvePoint(3, 0.9)).toDetails().chart)
    }

    // endregion

    private fun notDue() = fixture("memory-reviewed").let {
        it.copy(elapsedDays = 5, nextReviewAt = "2026-12-30T17:00:00Z", memory = it.memory!!.copy(retrievability = 0.9446))
    }

    private fun fixture(name: String): WordMemory = FsrsFixtures.data<FlashcardMemoryDto>(name).toDomain()
}
