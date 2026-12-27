package com.nhom21.english_learning_app.core.ui.components

import com.nhom21.english_learning_app.core.ui.retryWaitText
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.os.SystemClock
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.UiError
import com.nhom21.english_learning_app.core.ui.UiErrorKind
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlinx.coroutines.delay

private val LocalSkeletonPhase = staticCompositionLocalOf<State<Float>?> { null }

/** Place only the shapes for data that is missing. A skeleton shares one animation clock. */
@Composable
fun LoadingSkeleton(
    modifier: Modifier = Modifier,
    shimmer: Boolean = false,
    content: @Composable ColumnScope.() -> Unit,
) {
    val motion = rememberOwlaMotionActive()
    val phase = if (shimmer && motion && LocalSkeletonPhase.current == null) {
        rememberInfiniteTransition(label = "Owla skeleton").animateFloat(
            initialValue = 0f, targetValue = 1f,
            animationSpec = infiniteRepeatable(tween(1_650, easing = LinearEasing), RepeatMode.Restart),
            label = "Highlight",
        )
    } else LocalSkeletonPhase.current
    val loadingLabel = stringResource(R.string.state_loading)
    CompositionLocalProvider(LocalSkeletonPhase provides phase) {
        Column(
            modifier.semantics { contentDescription = loadingLabel },
            verticalArrangement = Arrangement.spacedBy(12.dp),
            content = content,
        )
    }
}

@Composable
fun SkeletonBlock(height: Dp, modifier: Modifier = Modifier, radius: Dp = 20.dp) {
    val phase = LocalSkeletonPhase.current
    val colors = roundColors()
    val shape = RoundedCornerShape(radius)
    Box(
        modifier.height(height).clip(shape).background(colors.border).drawWithCache {
            val band = size.width * 0.30f
            val brush = Brush.horizontalGradient(
                listOf(Color.Transparent, colors.surface.copy(alpha = 0.26f), Color.Transparent), endX = band,
            )
            onDrawBehind {
                if (phase != null && band > 0f) {
                    translate(left = (size.width + band) * phase.value - band) {
                        drawRect(brush, topLeft = Offset.Zero, size = Size(band, size.height))
                    }
                }
            }
        },
    )
}

@Composable
fun ErrorState(
    error: UiError,
    modifier: Modifier = Modifier,
    onRetry: (() -> Unit)? = null,
    retrying: Boolean = false,
    inline: Boolean = false,
    secondaryLabel: String? = null,
    onSecondary: (() -> Unit)? = null,
    message: String? = null,
) {
    val colors = roundColors()
    val waiting = rememberRetrySeconds(error)
    // Local latch covers taps before the caller's loading state has reached this composition.
    val pressedRetry = remember(error) { mutableStateOf(false) }
    LaunchedEffect(pressedRetry.value, retrying) {
        if (pressedRetry.value && !retrying) {
            delay(300)
            pressedRetry.value = false
        }
    }
    val retryLabel = if (waiting > 0) retryWaitText(waiting)
        else stringResource(R.string.state_retry)
    Column(
        modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
        horizontalAlignment = if (inline) Alignment.Start else Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (!inline) {
            val expression = when (error.kind) {
                UiErrorKind.CONNECTION, UiErrorKind.TIMEOUT, UiErrorKind.SECURE_CONNECTION, UiErrorKind.SERVER ->
                    OwlaExpression.Offline
                else -> OwlaExpression.Encourage
            }
            OwlaMascot(expression, Modifier.size(128.dp), animationsEnabled = false)
            Text(stringResource(R.string.state_error_title), color = colors.ink, style = OwlaType.h2)
        }
        Text(
            message ?: stringResource(error.message),
            color = colors.ink,
            style = OwlaType.body,
            textAlign = if (inline) TextAlign.Start else TextAlign.Center,
        )
        error.traceId?.let { id ->
            val context = LocalContext.current
            val copied = stringResource(R.string.state_trace_copied)
            val copyLabel = stringResource(R.string.state_trace_copy, id)
            val traceLabel = stringResource(R.string.state_trace, id)
            TextButton(
                onClick = {
                    val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    clipboard.setPrimaryClip(ClipData.newPlainText(copied, id))
                },
                modifier = Modifier.heightIn(min = 48.dp).semantics { onClick(label = copyLabel, action = null) },
            ) {
                Text(traceLabel, color = colors.accentInk, style = OwlaType.caption)
            }
        }
        if (onRetry != null && error.canRetry) {
            Owla3DButton(
                text = retryLabel,
                onClick = {
                    if (!pressedRetry.value && !retrying && waiting == 0L) {
                        pressedRetry.value = true
                        onRetry()
                    }
                },
                enabled = waiting == 0L && !retrying && !pressedRetry.value,
                isLoading = retrying,
                modifier = Modifier.heightIn(min = 48.dp),
            )
        }
        if (secondaryLabel != null && onSecondary != null) {
            TextButton(onSecondary, Modifier.heightIn(min = 48.dp)) { Text(secondaryLabel, color = colors.accentInk) }
        }
    }
}

internal suspend fun SnackbarHostState.showUiError(
    error: UiError,
    message: String,
    retryLabel: String,
    onRetry: () -> Unit,
) {
    val canRetry = error.canRetry && (error.retryAfterSeconds ?: 0) == 0L
    currentSnackbarData?.dismiss()
    if (showSnackbar(message, actionLabel = retryLabel.takeIf { canRetry }) == SnackbarResult.ActionPerformed) {
        onRetry()
    }
}

@Composable
internal fun rememberRetrySeconds(error: UiError): Long {
    val delaySeconds = error.retryAfterSeconds ?: return 0L
    val deadline = rememberSaveable(error) {
        val now = SystemClock.elapsedRealtime()
        now + delaySeconds.coerceIn(0, (Long.MAX_VALUE - now) / 1_000L) * 1_000L
    }
    fun remaining(): Long {
        val millis = deadline - SystemClock.elapsedRealtime()
        return if (millis <= 0L) 0L else (millis - 1L) / 1_000L + 1L
    }
    val seconds = remember(deadline) { mutableStateOf(remaining()) }
    LaunchedEffect(deadline) {
        while (seconds.value > 0L) {
            delay(250)
            seconds.value = remaining()
        }
    }
    return seconds.value
}

@Composable
fun EmptyState(
    title: String,
    modifier: Modifier = Modifier,
    description: String? = null,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
    expression: OwlaExpression = OwlaExpression.Sad,
    artSize: Dp = 128.dp,
    animateMascot: Boolean = false,
) {
    val colors = roundColors()
    Column(
        modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        OwlaMascot(expression, Modifier.size(artSize), animationsEnabled = animateMascot)
        Text(title, color = colors.ink, style = OwlaType.h2, textAlign = TextAlign.Center)
        description?.let { Text(it, color = colors.ink, style = OwlaType.body, textAlign = TextAlign.Center) }
        if (actionLabel != null && onAction != null) {
            Owla3DButton(actionLabel, onAction, Modifier.padding(top = 4.dp))
        }
    }
}
