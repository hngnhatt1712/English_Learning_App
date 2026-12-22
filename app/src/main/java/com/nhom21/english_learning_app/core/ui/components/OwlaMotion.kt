package com.nhom21.english_learning_app.core.ui.components

import android.database.ContentObserver
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.keyframes
import androidx.compose.animation.core.tween
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.currentStateAsState
import kotlin.math.PI
import kotlin.math.sin

private val LocalOwlaSystemMotionEnabled = compositionLocalOf<Boolean?> { null }

@Composable
internal fun OwlaMotionProvider(content: @Composable () -> Unit) {
    val enabled = rememberOwlaSystemMotionEnabled()
    CompositionLocalProvider(LocalOwlaSystemMotionEnabled provides enabled, content = content)
}

@Composable
internal fun rememberOwlaSystemMotionEnabled(): Boolean {
    LocalOwlaSystemMotionEnabled.current?.let { return it }
    val resolver = LocalContext.current.contentResolver
    val inspection = LocalInspectionMode.current
    fun readScale() = Settings.Global.getFloat(resolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f)
    var scale by remember(resolver, inspection) { mutableFloatStateOf(if (inspection) 0f else readScale()) }
    DisposableEffect(resolver, inspection) {
        val observer = object : ContentObserver(Handler(Looper.getMainLooper())) {
            override fun onChange(selfChange: Boolean) {
                scale = readScale()
            }
        }
        if (!inspection) {
            resolver.registerContentObserver(
                Settings.Global.getUriFor(Settings.Global.ANIMATOR_DURATION_SCALE), false, observer,
            )
            scale = readScale()
        }
        onDispose { if (!inspection) resolver.unregisterContentObserver(observer) }
    }
    return scale > 0f
}

@Composable
internal fun rememberOwlaMotionActive(minimumState: Lifecycle.State = Lifecycle.State.RESUMED): Boolean {
    val enabled = rememberOwlaSystemMotionEnabled()
    val lifecycleState by LocalLifecycleOwner.current.lifecycle.currentStateAsState()
    return enabled && lifecycleState.isAtLeast(minimumState)
}

internal const val AnswerPopMillis = 180
internal const val AnswerShakeMillis = 300

internal fun answerShakeOffset(phase: Float): Float =
    sin(phase * 4 * PI).toFloat() * (1f - phase)

/** Keep this composed from answer entry through grading so restored grades start at rest. */
@Composable
internal fun answerFeedbackMotion(
    questionKey: Any?,
    correct: Boolean?,
    neutral: Boolean = false,
): Modifier = key(questionKey) {
    val moving = rememberOwlaMotionActive(Lifecycle.State.STARTED)
    val progress = remember { Animatable(1f) }
    var previous by remember { mutableStateOf(correct) }
    LaunchedEffect(correct, moving, neutral) {
        val newGrade = correct != null && previous == null
        previous = correct
        progress.snapTo(1f)
        if (moving && !neutral && newGrade) {
            if (correct == true) {
                progress.animateTo(1f, keyframes {
                    durationMillis = AnswerPopMillis
                    1.04f at 75
                })
            } else {
                progress.snapTo(0f)
                progress.animateTo(1f, tween(AnswerShakeMillis, easing = LinearEasing))
            }
        }
    }
    if (!moving || neutral || correct == null) Modifier else Modifier.graphicsLayer {
        if (correct) {
            scaleX = progress.value
            scaleY = progress.value
        } else {
            translationX = 4.dp.toPx() * answerShakeOffset(progress.value)
        }
    }
}
