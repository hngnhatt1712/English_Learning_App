package com.nhom21.english_learning_app.core.feedback

import android.media.MediaMetadataRetriever
import android.os.SystemClock
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import com.nhom21.english_learning_app.core.ui.components.FeedbackSheet
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import androidx.compose.ui.test.junit4.StateRestorationTester
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test

class FeedbackDeviceTest {
    @get:Rule val compose = createComposeRule()

    @Test fun allSamplesLoadDecodeReleaseAndRecreate() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val player = AndroidSoundPlayer(context)
        try {
            assertFalse(player.play(Sfx.CORRECT, 1f)) // before load
            repeat(2) {
                instrumentation.runOnMainSync { player.preload() }
                val deadline = SystemClock.uptimeMillis() + 5000
                while (player.loadedCount() != 8 && SystemClock.uptimeMillis() < deadline) SystemClock.sleep(25)
                assertEquals(8, player.loadedCount())
                AndroidSoundPlayer.resources.values.forEach { resource ->
                    context.resources.openRawResourceFd(resource).use { descriptor ->
                        val metadata = MediaMetadataRetriever()
                        try {
                            metadata.setDataSource(descriptor.fileDescriptor, descriptor.startOffset, descriptor.length)
                            assertTrue(metadata.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toLong() in 1..1000)
                        } finally { metadata.release() }
                    }
                }
                instrumentation.runOnMainSync {
                    assertTrue(player.play(Sfx.CORRECT, 1f))
                    PronunciationActivity.begin()
                    try { assertFalse(player.play(Sfx.WRONG_SOFT, 1f)) } finally { PronunciationActivity.end() }
                    player.release()
                }
                assertEquals(0, player.loadedCount())
                assertFalse(player.play(Sfx.CORRECT, 1f))
            }
        } finally { instrumentation.runOnMainSync { player.release() } }
    }

    @Test fun feedbackSheetCorrectWrongAndRepairStaySingleAndNeutral() {
        val sounds = mutableListOf<Sfx>()
        val haptics = mutableListOf<HapticKind>()
        val response = mutableStateOf<Pair<Boolean, Boolean>?>(null)
        val manager = FeedbackManager(
            object : SoundPlayer {
                override fun play(sound: Sfx, rate: Float): Boolean { sounds.add(sound); return true }
                override fun stopAll() {}
            }, Haptics { kind, _ -> haptics.add(kind) }, { FeedbackSettings() },
            { FeedbackEnvironment() }, SystemClock::uptimeMillis,
        )
        compose.setContent {
            English_Learning_AppTheme {
                CompositionLocalProvider(LocalFeedbackManager provides manager) {
                    FeedbackSheet(
                        visible = response.value != null,
                        isCorrect = response.value?.first == true,
                        neutralFeedback = response.value?.second == true,
                        onContinue = {},
                    )
                }
            }
        }
        compose.runOnIdle { response.value = true to false }
        compose.waitUntil { sounds.size == 1 }
        compose.runOnIdle { response.value = null }
        compose.waitForIdle()
        compose.runOnIdle { response.value = false to false }
        compose.waitUntil { sounds.size == 2 }
        compose.runOnIdle { response.value = null }
        compose.waitForIdle()
        compose.runOnIdle { response.value = false to true }
        compose.waitForIdle()
        assertEquals(listOf(Sfx.CORRECT, Sfx.WRONG_SOFT), sounds)
        assertEquals(listOf(HapticKind.CONFIRM, HapticKind.REJECT), haptics)
    }

    @Test fun starCuesKeepOrderAndDoNotReplayAfterStateRestore() {
        val rates = mutableListOf<Float>()
        val manager = FeedbackManager(
            object : SoundPlayer {
                override fun play(sound: Sfx, rate: Float): Boolean { rates.add(rate); return true }
                override fun stopAll() {}
            }, Haptics { _, _ -> }, { FeedbackSettings() }, { FeedbackEnvironment() }, SystemClock::uptimeMillis,
        )
        val restoration = StateRestorationTester(compose)
        restoration.setContent {
            CompositionLocalProvider(LocalFeedbackManager provides manager) { StarFeedback(3, "result-1") }
        }
        compose.waitUntil(2000) { rates.size == 3 }
        restoration.emulateSavedInstanceStateRestore()
        compose.waitForIdle()
        assertEquals(listOf(1f, 1.1f, 1.2f), rates)
    }

    @Test fun quickStopAndRestartDiscardRemainingStarCues() {
        val owner = object : LifecycleOwner {
            override val lifecycle = LifecycleRegistry(this)
        }
        val sounds = mutableListOf<Sfx>()
        val manager = FeedbackManager(
            object : SoundPlayer {
                override fun play(sound: Sfx, rate: Float): Boolean {
                    sounds.add(sound)
                    return true
                }
                override fun stopAll() {}
            },
            Haptics { _, _ -> },
            { FeedbackSettings() },
            { FeedbackEnvironment(foreground = owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) },
            SystemClock::uptimeMillis,
        )
        compose.mainClock.autoAdvance = false
        compose.runOnUiThread { owner.lifecycle.currentState = Lifecycle.State.RESUMED }
        compose.setContent {
            CompositionLocalProvider(
                LocalFeedbackManager provides manager,
                LocalLifecycleOwner provides owner,
            ) {
                StarFeedback(3, "result-interrupted", cadenceMillis = 1000L)
            }
        }
        compose.mainClock.advanceTimeBy(32)
        compose.runOnIdle {
            assertEquals(listOf(Sfx.STAR_POP), sounds)
            owner.lifecycle.currentState = Lifecycle.State.CREATED
            owner.lifecycle.currentState = Lifecycle.State.RESUMED
        }
        compose.mainClock.advanceTimeBy(2500)
        compose.runOnIdle {
            assertEquals(listOf(Sfx.STAR_POP), sounds)
            owner.lifecycle.currentState = Lifecycle.State.DESTROYED
        }
    }

    @Test fun effectSurvivesRecompositionAndSavedStateWithoutReplay() {
        val calls = mutableListOf<Sfx>()
        val manager = FeedbackManager(
            object : SoundPlayer {
                override fun play(sound: Sfx, rate: Float): Boolean { calls.add(sound); return true }
                override fun stopAll() {}
            }, Haptics { _, _ -> }, { FeedbackSettings() }, { FeedbackEnvironment() }, SystemClock::uptimeMillis,
        )
        val unrelated = mutableStateOf(0)
        val restoration = StateRestorationTester(compose)
        restoration.setContent {
            CompositionLocalProvider(LocalFeedbackManager provides manager) {
                unrelated.value
                FeedbackEffect(FeedbackEvent.Correct, "question-1-check-1")
            }
        }
        compose.waitUntil { calls.size == 1 }
        compose.runOnIdle { unrelated.value++ }
        compose.waitForIdle()
        restoration.emulateSavedInstanceStateRestore()
        compose.waitForIdle()
        assertEquals(listOf(Sfx.CORRECT), calls)
    }
}
