package com.nhom21.english_learning_app.core.feedback

sealed interface FeedbackEvent {
    data object Tap : FeedbackEvent
    data object Correct : FeedbackEvent
    data object Wrong : FeedbackEvent
    data object MatchingWrong : FeedbackEvent
    data object RepairCorrect : FeedbackEvent
    data object RepairWrong : FeedbackEvent
    data object SwipeThreshold : FeedbackEvent
    data object Skip : FeedbackEvent
    data object Undo : FeedbackEvent
    data class StarPop(val index: Int) : FeedbackEvent
    data object Pass : FeedbackEvent
    data object Fail : FeedbackEvent
    data object Flip : FeedbackEvent
    data object Unlock : FeedbackEvent
}
enum class Sfx { TAP, CORRECT, WRONG_SOFT, STAR_POP, PASS, FAIL_SOFT, FLIP, UNLOCK }
enum class HapticKind { TICK, CONFIRM, REJECT }
data class FeedbackSettings(val soundEnabled: Boolean = true, val hapticEnabled: Boolean = true)
data class FeedbackEnvironment(
    val normalRinger: Boolean = true,
    val systemHaptics: Boolean = true,
    val hasVibrator: Boolean = true,
    val speechPlaying: Boolean = false,
    val foreground: Boolean = true,
)
data class FeedbackAction(val sound: Sfx? = null, val haptic: HapticKind? = null, val rate: Float = 1f)

object FeedbackPolicy {
    fun decide(event: FeedbackEvent, settings: FeedbackSettings, environment: FeedbackEnvironment): FeedbackAction {
        val intended = when (event) {
            // Tap audio is deliberately opt-in; avoid sound on every selection.
            FeedbackEvent.Tap -> FeedbackAction(haptic = HapticKind.TICK)
            FeedbackEvent.Correct -> FeedbackAction(Sfx.CORRECT, HapticKind.CONFIRM)
            FeedbackEvent.Wrong, FeedbackEvent.MatchingWrong -> FeedbackAction(Sfx.WRONG_SOFT, HapticKind.REJECT)
            FeedbackEvent.RepairCorrect -> FeedbackAction(Sfx.CORRECT, HapticKind.TICK)
            FeedbackEvent.RepairWrong, FeedbackEvent.Skip, FeedbackEvent.Undo -> FeedbackAction()
            FeedbackEvent.SwipeThreshold -> FeedbackAction(haptic = HapticKind.TICK)
            is FeedbackEvent.StarPop -> if (event.index in 0..2)
                FeedbackAction(Sfx.STAR_POP, HapticKind.TICK, 1f + event.index * 0.1f) else FeedbackAction()
            FeedbackEvent.Pass -> FeedbackAction(Sfx.PASS, HapticKind.CONFIRM)
            FeedbackEvent.Fail -> FeedbackAction(Sfx.FAIL_SOFT)
            FeedbackEvent.Flip -> FeedbackAction(Sfx.FLIP, HapticKind.TICK)
            FeedbackEvent.Unlock -> FeedbackAction(Sfx.UNLOCK, HapticKind.CONFIRM)
        }
        return intended.copy(
            sound = intended.sound.takeIf { settings.soundEnabled && environment.normalRinger && !environment.speechPlaying && environment.foreground },
            haptic = intended.haptic.takeIf { settings.hapticEnabled && environment.systemHaptics && environment.hasVibrator && environment.foreground },
        )
    }
}
