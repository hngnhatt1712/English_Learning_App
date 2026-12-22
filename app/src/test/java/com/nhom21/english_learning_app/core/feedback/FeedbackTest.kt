package com.nhom21.english_learning_app.core.feedback

import org.junit.Assert.*
import org.junit.Test

class FeedbackTest {
    private fun decide(e: FeedbackEvent, s: FeedbackSettings = FeedbackSettings(), env: FeedbackEnvironment = FeedbackEnvironment()) =
        FeedbackPolicy.decide(e, s, env)

    @Test fun soundOffKeepsHaptics() {
        assertEquals(FeedbackAction(haptic = HapticKind.CONFIRM), decide(FeedbackEvent.Correct, FeedbackSettings(false, true)))
    }
    @Test fun hapticsOffKeepsSound() {
        assertEquals(FeedbackAction(Sfx.CORRECT), decide(FeedbackEvent.Correct, FeedbackSettings(true, false)))
    }
    @Test fun bothOffSuppressEverything() {
        assertEquals(FeedbackAction(), decide(FeedbackEvent.Wrong, FeedbackSettings(false, false)))
    }
    @Test fun silentAndVibrateRingersSuppressSound() {
        listOf("silent", "vibrate").forEach {
            assertNull(decide(FeedbackEvent.Pass, env = FeedbackEnvironment(normalRinger = false)).sound)
        }
    }
    @Test fun disabledSystemHapticsAreRespected() {
        assertNull(decide(FeedbackEvent.Wrong, env = FeedbackEnvironment(systemHaptics = false)).haptic)
    }
    @Test fun missingVibratorIsSafe() {
        assertNull(decide(FeedbackEvent.SwipeThreshold, env = FeedbackEnvironment(hasVibrator = false)).haptic)
    }
    @Test fun learningEventsMapToTheAuthoredSamples() {
        val expected = mapOf(
            FeedbackEvent.Correct to Sfx.CORRECT, FeedbackEvent.Wrong to Sfx.WRONG_SOFT,
            FeedbackEvent.MatchingWrong to Sfx.WRONG_SOFT, FeedbackEvent.Pass to Sfx.PASS,
            FeedbackEvent.Fail to Sfx.FAIL_SOFT, FeedbackEvent.Flip to Sfx.FLIP, FeedbackEvent.Unlock to Sfx.UNLOCK,
        )
        expected.forEach { (event, sample) -> assertEquals(sample, decide(event).sound) }
        assertNull(decide(FeedbackEvent.Fail).haptic)
    }
    @Test fun skipAndUndoAreEntirelyNeutral() {
        listOf(FeedbackEvent.Skip, FeedbackEvent.Undo).forEach { assertEquals(FeedbackAction(), decide(it)) }
    }
    @Test fun repairWrongHasNoNegativeCue() {
        assertEquals(FeedbackAction(), decide(FeedbackEvent.RepairWrong))
        assertEquals(Sfx.CORRECT, decide(FeedbackEvent.RepairCorrect).sound)
    }
    @Test fun starsIncreasePitchInOrder() {
        assertEquals(listOf(1f, 1.1f, 1.2f), (0..2).map { decide(FeedbackEvent.StarPop(it)).rate })
        assertTrue((0..2).all { decide(FeedbackEvent.StarPop(it)).sound == Sfx.STAR_POP })
    }
    @Test fun invalidStarIndexIsSilent() {
        assertEquals(FeedbackAction(), decide(FeedbackEvent.StarPop(-1)))
        assertEquals(FeedbackAction(), decide(FeedbackEvent.StarPop(3)))
    }
    @Test fun speechTakesPriorityWithoutSuppressingHaptics() {
        val result = decide(FeedbackEvent.Correct, env = FeedbackEnvironment(speechPlaying = true))
        assertNull(result.sound)
        assertEquals(HapticKind.CONFIRM, result.haptic)
    }
    @Test fun backgroundNeverMakesCues() {
        assertEquals(FeedbackAction(), decide(FeedbackEvent.Wrong, env = FeedbackEnvironment(foreground = false)))
    }
    @Test fun tapAndSwipeUseOnlyTicks() {
        listOf(FeedbackEvent.Tap, FeedbackEvent.SwipeThreshold).forEach {
            assertEquals(FeedbackAction(haptic = HapticKind.TICK), decide(it))
        }
    }
    @Test fun oneKeyCanOnlyBeConsumedOnce() {
        val f = Fixture()
        f.manager.emit(FeedbackEvent.Correct, "check-1")
        f.now += 500
        f.manager.emit(FeedbackEvent.Correct, "check-1")
        assertEquals(1, f.sound.calls.size)
    }
    @Test fun differentKeysCanEmitAgain() {
        val f = Fixture()
        f.manager.emit(FeedbackEvent.Correct, "check-1")
        f.now += 150
        f.manager.emit(FeedbackEvent.Correct, "check-2")
        assertEquals(2, f.sound.calls.size)
    }
    @Test fun rapidRepeatedEventsAreThrottledButStarsKeepTheirCadence() {
        val f = Fixture()
        repeat(5) { f.manager.emit(FeedbackEvent.MatchingWrong); f.now += 10 }
        assertEquals(1, f.sound.calls.size)
        f.sound.calls.clear()
        repeat(3) { f.manager.emit(FeedbackEvent.StarPop(it)); f.now += 150 }
        assertEquals(listOf(1f, 1.1f, 1.2f), f.sound.calls.map { it.second })
    }
    @Test fun mutedCueIsConsumedAndNeverQueued() {
        val f = Fixture()
        f.settings = FeedbackSettings(false, false)
        f.manager.emit(FeedbackEvent.Pass, "result")
        f.settings = FeedbackSettings()
        f.now += 500
        f.manager.emit(FeedbackEvent.Pass, "result")
        assertTrue(f.sound.calls.isEmpty())
    }
    @Test fun unloadedSampleIsDroppedWithoutRetry() {
        val f = Fixture()
        f.sound.ready = false
        f.manager.emit(FeedbackEvent.Correct, "check")
        f.sound.ready = true
        f.now += 500
        f.manager.emit(FeedbackEvent.Correct, "check")
        assertEquals(1, f.sound.attempts)
        assertTrue(f.sound.calls.isEmpty())
    }
    @Test fun changedPreferencesApplyToTheNextEventAndSilenceStopsStreams() {
        val f = Fixture()
        f.manager.emit(FeedbackEvent.Correct)
        f.settings = FeedbackSettings(false, false)
        f.now += 500
        f.manager.emit(FeedbackEvent.Correct)
        f.manager.silence()
        assertEquals(1, f.sound.calls.size)
        assertEquals(1, f.haptics)
        assertEquals(1, f.sound.stops)
    }

    private class Fixture {
        val sound = FakeSound()
        var settings = FeedbackSettings()
        var now = 0L
        var haptics = 0
        val manager = FeedbackManager(sound, Haptics { _, _ -> haptics++ }, { settings }, { FeedbackEnvironment() }, { now })
    }
    private class FakeSound : SoundPlayer {
        val calls = mutableListOf<Pair<Sfx, Float>>()
        var ready = true
        var attempts = 0
        var stops = 0
        override fun play(sound: Sfx, rate: Float): Boolean {
            attempts++
            if (ready) calls.add(sound to rate)
            return ready
        }
        override fun stopAll() { stops++ }
    }
}
