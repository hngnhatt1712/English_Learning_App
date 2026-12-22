package com.nhom21.english_learning_app.core.ui.components

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class OwlaMotionTest {
    @Test fun progressWithoutQuestionsIsEmpty() {
        assertEquals(0f, progressPillFraction(4, 0), 0f)
        assertEquals(0f, progressPillFraction(4, -1), 0f)
    }

    @Test fun progressClampsToBarBounds() {
        assertEquals(0f, progressPillFraction(-1, 10), 0f)
        assertEquals(1f, progressPillFraction(12, 10), 0f)
        assertEquals(0.3f, progressPillFraction(3, 10), 0f)
    }

    @Test fun eachVisibleProgressChangeCanSweep() {
        assertTrue(shouldSweepProgress(0f, 0.1f, true))
        assertTrue(shouldSweepProgress(0.1f, 0.2f, true))
        assertTrue(shouldSweepProgress(0.9f, 1f, true))
        assertTrue(shouldSweepProgress(0.8f, 0.6f, true))
    }

    @Test fun restoredUnchangedAndEmptyProgressStayStatic() {
        assertFalse(shouldSweepProgress(0.3f, 0.3f, true))
        assertFalse(shouldSweepProgress(1f, 0f, true))
        assertFalse(shouldSweepProgress(0.2f, 0.4f, false))
    }

    @Test fun shakeReturnsToRest() {
        assertEquals(0f, answerShakeOffset(0f), 0f)
        assertEquals(0f, answerShakeOffset(1f), 0f)
    }

    @Test fun shakeAlternatesThroughTwoCyclesAndDecays() {
        assertTrue(answerShakeOffset(0.125f) > 0f)
        assertTrue(answerShakeOffset(0.375f) < 0f)
        assertTrue(answerShakeOffset(0.625f) > 0f)
        assertTrue(answerShakeOffset(0.875f) < 0f)
        assertTrue(answerShakeOffset(0.125f) > answerShakeOffset(0.625f))
    }

    @Test fun answerFeedbackKeepsTheSpecifiedCadence() {
        assertEquals(180, AnswerPopMillis)
        assertEquals(300, AnswerShakeMillis)
        assertEquals(150, StarPopCadenceMillis)
    }
}
