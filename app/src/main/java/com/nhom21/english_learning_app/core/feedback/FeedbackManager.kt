package com.nhom21.english_learning_app.core.feedback

interface SoundPlayer {
    fun play(sound: Sfx, rate: Float): Boolean
    fun stopAll()
}
fun interface HapticTarget { fun perform(kind: HapticKind) }
fun interface Haptics { fun perform(kind: HapticKind, target: HapticTarget?) }

/** No Android references or retained Activity/View; all calls are serialized by the UI thread. */
class FeedbackManager(
    private val sound: SoundPlayer,
    private val haptics: Haptics,
    private val settings: () -> FeedbackSettings,
    private val environment: () -> FeedbackEnvironment,
    private val nowMillis: () -> Long,
) {
    private val consumed = LinkedHashSet<String>()
    private val recent = mutableMapOf<FeedbackEvent, Long>()

    fun emit(event: FeedbackEvent, key: String? = null, target: HapticTarget? = null) {
        // Consume even if muted, backgrounded or not loaded: never replay an old cue later.
        if (key != null && !consumed.add(key)) return
        if (consumed.size > 512) consumed.remove(consumed.first())
        val now = nowMillis()
        val last = recent[event]
        if (last != null && now - last in 0 until 80) return
        recent[event] = now
        val action = FeedbackPolicy.decide(event, settings(), environment())
        action.sound?.let { sound.play(it, action.rate) }
        action.haptic?.let { haptics.perform(it, target) }
    }

    fun silence() = sound.stopAll()
}
