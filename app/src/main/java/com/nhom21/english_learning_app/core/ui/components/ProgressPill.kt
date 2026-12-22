package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.progressSemantics
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlinx.coroutines.launch

enum class ProgressPillTone { Primary, Secondary }

private class ProgressPillMotionState(var previous: Float? = null)

private val LocalProgressPillMotion = staticCompositionLocalOf<ProgressPillMotionState?> { null }

/** One pill can keep its previous target while the question and its slot are replaced. */
@Composable
internal fun ProgressPillMotionScope(content: @Composable () -> Unit) {
    if (LocalProgressPillMotion.current != null) {
        content()
    } else {
        val state = remember { ProgressPillMotionState() }
        CompositionLocalProvider(LocalProgressPillMotion provides state, content = content)
    }
}

internal fun progressPillFraction(completed: Int, total: Int): Float =
    if (total > 0) completed.coerceIn(0, total).toFloat() / total else 0f

internal fun shouldSweepProgress(previous: Float, fraction: Float, motionEnabled: Boolean): Boolean =
    motionEnabled && fraction > 0f && fraction != previous

@Composable
fun ProgressPill(
    completed: Int,
    total: Int,
    caption: String?,
    stars: Int?,
    modifier: Modifier = Modifier,
    tone: ProgressPillTone = ProgressPillTone.Primary,
    fillColor: Color? = null,
) {
    val colors = roundColors()
    val fraction = progressPillFraction(completed, total)
    val fill = fillColor ?: when (tone) {
        ProgressPillTone.Primary -> colors.primaryFace
        ProgressPillTone.Secondary -> OwlaColors.SecondaryBase
    }
    val moving = rememberOwlaMotionActive()
    val motionState = LocalProgressPillMotion.current ?: remember { ProgressPillMotionState() }
    val fillProgress = remember(motionState) { Animatable(motionState.previous ?: fraction) }
    val sweep = remember { Animatable(1f) }
    LaunchedEffect(fraction, moving, motionState) {
        val previous = motionState.previous ?: fraction
        val changed = fraction != previous
        val sweepNow = shouldSweepProgress(previous, fraction, moving)
        motionState.previous = fraction
        sweep.snapTo(1f)
        if (moving && changed) {
            launch { fillProgress.animateTo(fraction, tween(200)) }
            if (sweepNow) {
                sweep.snapTo(0f)
                sweep.animateTo(1f, tween(520, easing = LinearEasing))
            }
        } else {
            fillProgress.snapTo(fraction)
        }
    }
    val captionStyle = OwlaType.caption.copy(fontSize = 14.sp)
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier.weight(1f).height(16.dp).clip(CircleShape)
                    .background(colors.border).progressSemantics(fraction)
                    .drawWithCache {
                        val inset = 4.dp.toPx()
                        val glossTop = 3.dp.toPx()
                        val glossHeight = 2.dp.toPx()
                        val glossRadius = CornerRadius(glossHeight / 2f)
                        val fillRadius = CornerRadius(size.height / 2f)
                        val bandWidth = 64.dp.toPx().coerceAtMost(size.width)
                        val gloss = Brush.horizontalGradient(
                            listOf(Color.Transparent, Color.White.copy(alpha = 0.40f), Color.Transparent),
                            endX = bandWidth,
                        )
                        val staticGloss = Color.White.copy(alpha = 0.28f)
                        val rtl = layoutDirection == LayoutDirection.Rtl
                        onDrawBehind {
                            val width = size.width * if (moving) fillProgress.value else fraction
                            if (width <= 0f) return@onDrawBehind
                            val fillLeft = if (rtl) size.width - width else 0f
                            drawRoundRect(fill, Offset(fillLeft, 0f), Size(width, size.height), fillRadius)
                            val glossWidth = width - 2 * inset
                            if (glossWidth <= 0f) return@onDrawBehind
                            val left = fillLeft + inset
                            val right = left + glossWidth
                            drawRoundRect(staticGloss, Offset(left, glossTop), Size(glossWidth, glossHeight), glossRadius)
                            val phase = if (moving) sweep.value else 1f
                            if (phase < 1f) {
                                val x = left - bandWidth + (glossWidth + bandWidth) * (if (rtl) 1f - phase else phase)
                                clipRect(left = left, right = right) {
                                    translate(left = x, top = glossTop) {
                                        drawRoundRect(gloss, size = Size(bandWidth, glossHeight), cornerRadius = glossRadius)
                                    }
                                }
                            }
                        }
                    }
            )
        }
        if (stars != null) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Image(painterResource(R.drawable.ic_star), null, Modifier.size(24.dp))
                Text(stringResource(R.string.round_saved_stars, stars), color = colors.ink, style = captionStyle)
            }
        }
        if (caption != null) Text(caption, style = captionStyle, color = colors.accentInk)
    }
}
