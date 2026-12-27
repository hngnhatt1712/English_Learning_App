package com.nhom21.english_learning_app.domain.model

import com.nhom21.english_learning_app.domain.model.MemoryDisplay.Level
import com.nhom21.english_learning_app.domain.model.MemoryDisplay.NotReviewed
import com.nhom21.english_learning_app.domain.model.MemoryDisplay.ReviewToday
import com.nhom21.english_learning_app.domain.model.MemoryStrength.FADING
import com.nhom21.english_learning_app.domain.model.MemoryStrength.FAIR
import com.nhom21.english_learning_app.domain.model.MemoryStrength.STRONG
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MemoryDisplayTest {
    private val days = listOf(null, 0, 1)

    /** Written out by hand on purpose: computing the percentage here would repeat the code under test. */
    private val percents = mapOf(null to null, 0.0 to 0, 0.6850 to 68, 0.8998 to 89, 1.0 to 100)

    @Test
    fun everyCombinationFollowsTheRules() {
        var checked = 0
        for (level in MemoryLevel.entries + null) for (day in days) for ((r, percent) in percents) {
            val expected = when (level) {
                null, MemoryLevel.UNKNOWN -> null
                MemoryLevel.NOT_REVIEWED -> NotReviewed
                MemoryLevel.FORGETTING -> if (day == 0) ReviewToday else Level(FADING, percent)
                MemoryLevel.FAIR -> Level(FAIR, percent)
                MemoryLevel.STRONG -> Level(STRONG, percent)
            }
            assertEquals("$level, $day days, $r", expected, MemoryDisplay.of(level, day, r))
            checked++
        }
        assertEquals(6 * 3 * 5, checked)
    }

    @Test
    fun justForgottenWordNeverShowsItsFullRetrievability() {
        assertEquals(ReviewToday, MemoryDisplay.of(MemoryLevel.FORGETTING, 0, 1.0))
    }

    @Test
    fun unreviewedWordHasNoPercentage() {
        assertEquals(NotReviewed, MemoryDisplay.of(MemoryLevel.NOT_REVIEWED, null, null))
        assertEquals(NotReviewed, MemoryDisplay.of(MemoryLevel.NOT_REVIEWED, 0, 0.0))
    }

    /** The server decides the level, even when the number looks like another one. */
    @Test
    fun levelIsNeverDerivedFromTheRetrievability() {
        assertEquals(Level(FAIR, 95), MemoryDisplay.of(MemoryLevel.FAIR, 2, 0.95))
        assertEquals(Level(STRONG, 10), MemoryDisplay.of(MemoryLevel.STRONG, 2, 0.10))
    }

    @Test
    fun sm2AndOldBackendsShowNothing() {
        for (day in days) assertNull(MemoryDisplay.of(null, day, null))
    }
}
