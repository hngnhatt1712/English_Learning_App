package com.nhom21.english_learning_app.domain.model

import com.nhom21.english_learning_app.domain.model.FlashcardRating.GOOD
import com.nhom21.english_learning_app.domain.model.MemorySimulationIssue.DayBeforePrevious
import com.nhom21.english_learning_app.domain.model.MemorySimulationIssue.DayOutOfRange
import com.nhom21.english_learning_app.domain.model.MemorySimulationIssue.FirstDayNotZero
import com.nhom21.english_learning_app.domain.model.MemorySimulationIssue.ReviewCountOutOfRange
import com.nhom21.english_learning_app.domain.model.MemorySimulationIssue.TargetRetentionOutOfRange
import org.junit.Assert.assertEquals
import org.junit.Test

class FlashcardMemoryRulesTest {

    @Test
    fun percentRoundsDownWithoutFloatingPointLoss() {
        mapOf(1.0 to 100, 0.9999 to 99, 0.9 to 90, 0.8998 to 89, 0.58 to 58, 0.29 to 29, 0.0 to 0)
            .forEach { (value, percent) -> assertEquals("$value", percent, retrievabilityPercent(value)) }
    }

    @Test
    fun percentMatchesIntegerDivisionForEveryFourDecimalValue() {
        for (n in 0..10_000) {
            // Parsed from text, the way the value arrives in JSON.
            val value = n.toBigDecimal().movePointLeft(4).toPlainString().toDouble()
            assertEquals("$value", n / 100, retrievabilityPercent(value))
        }
    }

    @Test
    fun onlyForgettingWithZeroIntervalNeedsReviewToday() {
        for (level in MemoryLevel.entries + null) for (days in listOf(0, 1, null)) {
            assertEquals("$level/$days", level == MemoryLevel.FORGETTING && days == 0, needsReviewToday(level, days))
        }
        assertEquals(true, needsReviewToday(MemoryLevel.FORGETTING, 0))
    }

    @Test
    fun simulationInputAtItsLimitsIsValid() {
        assertEquals(emptyList<Any>(), input(80, 0).validate())
        assertEquals(emptyList<Any>(), input(95, 0, 0, 365, 365).validate())
        assertEquals(emptyList<Any>(), input(90, *IntArray(20)).validate())
    }

    @Test
    fun simulationInputReportsEachIssue() {
        assertEquals(listOf(TargetRetentionOutOfRange), input(79, 0).validate())
        assertEquals(listOf(TargetRetentionOutOfRange), input(96, 0).validate())
        assertEquals(listOf(ReviewCountOutOfRange), input(90).validate())
        assertEquals(listOf(ReviewCountOutOfRange), input(90, *IntArray(21)).validate())
        assertEquals(listOf(FirstDayNotZero()), input(90, 1, 2).validate())
        assertEquals(listOf(DayOutOfRange(1)), input(90, 0, 366).validate())
        assertEquals(listOf(DayOutOfRange(0)), input(90, -1, 0).validate())
        assertEquals(listOf(DayBeforePrevious(2)), input(90, 0, 5, 4).validate())
        assertEquals(listOf(TargetRetentionOutOfRange, FirstDayNotZero(), DayBeforePrevious(1)), input(0, 3, 2).validate())
    }

    private fun input(percent: Int, vararg days: Int) =
        MemorySimulationInput(percent, days.map { SimulatedReviewInput(it, GOOD) })
}
