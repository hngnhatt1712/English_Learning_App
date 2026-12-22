package com.nhom21.english_learning_app.core.feedback

import android.os.Build
import android.view.HapticFeedbackConstants
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.platform.LocalView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.delay
import java.util.UUID

val LocalFeedbackManager = staticCompositionLocalOf<FeedbackManager?> { null }

@Composable
private fun rememberFeedbackDispatch(): (FeedbackEvent, String?) -> Unit {
    val manager = LocalFeedbackManager.current
    val view = LocalView.current
    val inspecting = LocalInspectionMode.current
    return remember(manager, view, inspecting) {
        { event, eventId ->
            if (!inspecting) manager?.emit(event, key = eventId, target = HapticTarget { kind ->
                val constant = when (kind) {
                    HapticKind.TICK -> HapticFeedbackConstants.CLOCK_TICK
                    HapticKind.CONFIRM -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.KEYBOARD_TAP
                    HapticKind.REJECT -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.CLOCK_TICK
                }
                // No IGNORE_* flags: View and system settings remain authoritative.
                view.performHapticFeedback(constant)
            })
        }
    }
}

@Composable
fun rememberFeedback(): (FeedbackEvent) -> Unit {
    val dispatch = rememberFeedbackDispatch()
    return remember(dispatch) { { event -> dispatch(event, null) } }
}

@Composable
fun FeedbackHost(runtime: AndroidFeedback, content: @Composable () -> Unit) {
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(runtime, lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            try {
                // Decode asynchronously only after the initial UI frames.
                withFrameNanos { }
                withFrameNanos { }
                runtime.start()
                awaitCancellation()
            } finally {
                runtime.stop()
            }
        }
    }
    CompositionLocalProvider(LocalFeedbackManager provides runtime.manager, content = content)
}

@Composable
fun StarFeedback(stars: Int, eventKey: Any, cadenceMillis: Long = 150L) {
    val dispatch = rememberFeedbackDispatch()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val ticket = rememberSaveable(eventKey) { UUID.randomUUID().toString() }
    var claimed by rememberSaveable(eventKey) { mutableStateOf(false) }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { claimed = true }
    LaunchedEffect(lifecycle, eventKey) {
        if (!lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) {
            claimed = true
            return@LaunchedEffect
        }
        lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            if (claimed) return@repeatOnLifecycle
            claimed = true
            repeat(stars.coerceIn(0, 3)) { index ->
                if (index > 0) delay(cadenceMillis)
                dispatch(FeedbackEvent.StarPop(index), "$ticket/$index")
            }
        }
    }
}

/** Save the claim before dispatch. Recomposition, state restore and background return stay silent. */
@Composable
fun FeedbackEffect(event: FeedbackEvent?, eventKey: Any?) {
    val manager = LocalFeedbackManager.current
    val dispatch = rememberFeedbackDispatch()
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    val key = eventKey?.let { "$it|$event" }
    var claimed by rememberSaveable(key) { mutableStateOf(false) }
    val ticket = rememberSaveable(key) { UUID.randomUUID().toString() }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { if (event != null) claimed = true }
    LaunchedEffect(key, event) {
        if (event != null && key != null && !claimed) {
            claimed = true
            if (manager != null && lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) dispatch(event, ticket)
        }
    }
}
