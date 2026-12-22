package com.nhom21.english_learning_app.core.ui

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Updates the UI only. Reaching zero never resubmits a request. */
internal fun CoroutineScope.startRetryCountdown(error: UiError, onTick: (Long) -> Unit) {
    val seconds = error.retryAfterSeconds ?: return
    onTick(seconds)
    if (seconds == 0L) return
    launch {
        for (remaining in seconds - 1 downTo 0L) {
            delay(1_000)
            onTick(remaining)
        }
    }
}
