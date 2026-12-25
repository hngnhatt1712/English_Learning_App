package com.nhom21.english_learning_app.domain.model

import com.nhom21.english_learning_app.domain.model.ReviewInterval.Days
import com.nhom21.english_learning_app.domain.model.ReviewInterval.Months
import com.nhom21.english_learning_app.domain.model.ReviewInterval.Today
import com.nhom21.english_learning_app.domain.model.ReviewInterval.Years
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ReviewIntervalTest {
    @Test
    fun bucketsFollowTheContract() {
        val expected = mapOf(
            0 to Today,
            1 to Days(1), 2 to Days(2), 8 to Days(8), 29 to Days(29),
            30 to Months(1), 44 to Months(1), 45 to Months(2), 364 to Months(12),
            365 to Years(1), 366 to Years(1), 547 to Years(1), 548 to Years(2), 730 to Years(2),
        )
        expected.forEach { (days, interval) -> assertEquals("$days days", interval, ReviewInterval.of(days)) }
    }

    @Test
    fun nothingIsShownWithoutAUsableInterval() {
        assertNull(ReviewInterval.of(null))
        assertNull(ReviewInterval.of(-1))
        assertNull(ReviewInterval.of(Int.MIN_VALUE))
    }

    @Test
    fun roundingDoesNotOverflow() {
        assertEquals(Years(5_883_517), ReviewInterval.of(Int.MAX_VALUE))
    }

    @Test
    fun eachRatingReadsItsOwnPreview() {
        val preview = IntervalPreview(again = 0, hard = 1, good = 2, easy = 8)
        assertEquals(listOf(0, 1, 2, 8), FlashcardRating.entries.map(preview::daysFor))
    }
}
