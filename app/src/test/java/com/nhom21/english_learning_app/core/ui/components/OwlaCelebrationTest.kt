package com.nhom21.english_learning_app.core.ui.components

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class OwlaCelebrationTest {
    private val frames = (0..CelebrationMillis step 8).map { celebrationPose(it.toFloat()) }

    @Test
    fun openingGrowsFromSmallAndEndsAtRest() {
        assertEquals(0.6f, frames.first().scaleX, 0.001f)
        assertEquals(OwlaCelebrationPose(), celebrationPose(CelebrationMillis.toFloat()))
    }

    @Test
    fun hopsStayWithinTheirHeightAndTiltAndLandThreeTimes() {
        assertTrue(frames.maxOf { it.lift } in 14f..18f)
        assertTrue(frames.all { it.lift >= 0f && abs(it.tilt) <= 4f })
        assertEquals(3, frames.zipWithNext().count { (a, b) -> a.lift == 0f && b.lift > 0f })
    }

    @Test
    fun movementHasNoVisibleJumpBetweenFrames() {
        frames.zipWithNext().forEachIndexed { index, (a, b) ->
            assertTrue("scale at ${index * 8}ms", abs(a.scaleY - b.scaleY) < 0.045f)
            assertTrue("lift at ${index * 8}ms", abs(a.lift - b.lift) < 1.5f)
        }
    }

    @Test
    fun confettiStartsBehindOwlaStaysInReachAndDisappears() {
        val pieces = confettiPieces(36)
        assertEquals(36, pieces.size)
        pieces.forEach { piece ->
            assertEquals(0f, piece.at(0f).x, 0f)
            for (time in 0..CelebrationMillis step 100) {
                val at = piece.at(time.toFloat())
                assertTrue(abs(at.x) <= 1f && abs(at.y) <= 1f && at.fall >= 0f)
            }
        }
        assertEquals(1f, confettiAlpha(500f), 0f)
        assertEquals(0f, confettiAlpha(CelebrationMillis.toFloat()), 0f)
    }
}
