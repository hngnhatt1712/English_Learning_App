package com.nhom21.english_learning_app.core.notifications

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class NotificationLink(val target: NotificationTarget, val generation: String?) {
    internal fun belongsTo(currentGeneration: String): Boolean =
        generation == null || generation == currentGeneration
}

/** Holds at most one unconsumed link in memory across Activity recreation. */
class NotificationLinks {
    private val queued = MutableStateFlow<NotificationLink?>(null)
    val pending = queued.asStateFlow()

    fun offer(link: NotificationLink) {
        queued.value = link
    }

    fun consume(link: NotificationLink): Boolean = queued.compareAndSet(link, null)

    fun clear() {
        queued.value = null
    }
}
