package com.nhom21.english_learning_app.core.ui

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.pluralStringResource
import com.nhom21.english_learning_app.R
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

@Composable
internal fun retryWaitText(seconds: Long): String = pluralStringResource(
    R.plurals.state_retry_wait,
    seconds.coerceIn(0L, Int.MAX_VALUE.toLong()).toInt(),
    seconds,
)
