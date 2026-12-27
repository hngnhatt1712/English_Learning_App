package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.tooling.preview.PreviewLightDark
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import kotlinx.coroutines.isActive
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.min
import kotlin.math.sin
import kotlin.random.Random

/** The artwork is 500px wide, so it is never shown larger than this. */
internal val OwlaCelebrationSize = 210.dp

/** Empty space above Owla for the hops and the highest confetti. */
internal val OwlaCelebrationHeadroom = 40.dp

/**
 * The one celebration of the app: Owla jumps in front of a burst of confetti, then keeps a slow bounce.
 *
 * The opening plays once per [celebrationKey] and is not repeated after recomposition or rotation.
 * All motion is read in the layer and draw phases, so frames do not recompose. Motion stops while the app
 * is in the background. With system animations off, Owla stands still beside a few resting pieces.
 * Decorative: screen readers skip it. Set [playIntro] to false when the opening was already shown;
 * it is read once per key, so it may change right after the first frame.
 */
@Composable
internal fun OwlaCelebration(
    celebrationKey: Any,
    modifier: Modifier = Modifier,
    owlaSize: Dp = OwlaCelebrationSize,
    playIntro: Boolean = true,
) {
    val motionEnabled = rememberOwlaSystemMotionEnabled()
    val moving = rememberOwlaMotionActive()
    var played by rememberSaveable(celebrationKey) { mutableStateOf(!playIntro) }
    var introRunning by remember(celebrationKey) { mutableStateOf(false) }
    val clock = remember(celebrationKey) { Animatable(0f) }
    val bounce = remember(celebrationKey) { Animatable(0f) }

    LaunchedEffect(celebrationKey, moving) {
        bounce.snapTo(0f)
        if (!moving) return@LaunchedEffect
        if (!played) {
            played = true
            introRunning = true
            try {
                clock.animateTo(CelebrationMillis.toFloat(), tween(CelebrationMillis, easing = LinearEasing))
            } finally {
                introRunning = false
            }
        }
        while (isActive) {
            bounce.animateTo(1f, tween(IdleHalfCycleMillis, easing = FastOutSlowInEasing))
            bounce.animateTo(0f, tween(IdleHalfCycleMillis, easing = FastOutSlowInEasing))
        }
    }

    val waiting = motionEnabled && !played
    Box(modifier.fillMaxWidth().height(owlaSize + OwlaCelebrationHeadroom), contentAlignment = Alignment.BottomCenter) {
        if (introRunning) {
            Confetti(ConfettiCount, owlaSize) { clock.value }
        } else if (!motionEnabled) {
            Confetti(StaticConfettiCount, owlaSize) { StaticConfettiMillis }
        }
        Image(
            painterResource(R.drawable.ic_owla_celebrate_body), contentDescription = null,
            modifier = Modifier.size(owlaSize).graphicsLayer {
                val pose = when {
                    introRunning -> celebrationPose(clock.value)
                    waiting -> celebrationPose(0f)
                    else -> OwlaCelebrationPose(
                        scaleX = 1f + bounce.value * 0.010f, scaleY = 1f - bounce.value * 0.022f,
                    )
                }
                // Owla's standing foot in the 500 x 500 artwork: squash, stretch and tilt start there.
                transformOrigin = TransformOrigin(0.45f, 0.92f)
                scaleX = pose.scaleX
                scaleY = pose.scaleY
                rotationZ = pose.tilt
                translationY = -pose.lift.dp.toPx()
            },
        )
    }
}

@Composable
private fun Confetti(count: Int, owlaSize: Dp, millis: () -> Float) {
    val pieces = remember(count) { confettiPieces(count) }
    Spacer(
        Modifier.fillMaxWidth().height(owlaSize + OwlaCelebrationHeadroom).drawWithCache {
            val stroke = Stroke(5.dp.toPx(), cap = StrokeCap.Round)
            val paths = pieces.map { piece ->
                val half = piece.length.dp.toPx() / 2f
                Path().apply {
                    moveTo(-half, 0f)
                    quadraticTo(0f, piece.bend.dp.toPx(), half, 0f)
                }
            }
            // Pieces leave from behind Owla's belly, which covers them even at the small starting size.
            // They never pass the top or the sides of this box.
            val origin = Offset(size.width / 2f, size.height - owlaSize.toPx() * 0.36f)
            val dp = 1.dp.toPx()
            val margin = 10 * dp
            val reachX = (min(size.width / 2f, owlaSize.toPx() * 0.92f) - margin).coerceAtLeast(0f)
            val reachUp = (origin.y - margin).coerceAtLeast(0f)
            val reachDown = owlaSize.toPx() * 0.34f
            onDrawBehind {
                val now = millis()
                val alpha = confettiAlpha(now)
                if (alpha <= 0f) return@onDrawBehind
                pieces.forEachIndexed { index, piece ->
                    val at = piece.at(now)
                    withTransform({
                        translate(
                            origin.x + at.x * reachX + at.sway * dp,
                            origin.y + at.y * (if (at.y < 0f) reachUp else reachDown) + at.fall * dp,
                        )
                        rotate(at.rotation, pivot = Offset.Zero)
                        scale(1f, at.flip, pivot = Offset.Zero)
                    }) {
                        drawPath(paths[index], ConfettiColors[index % ConfettiColors.size], alpha, stroke)
                    }
                }
            }
        },
    )
}

internal const val CelebrationMillis = 3_000
/** Owla has landed on the screen; the rest of the page may start to appear. */
internal const val CelebrationEntranceMillis = 500
private const val IdleHalfCycleMillis = 1_400
private const val ConfettiCount = 36
private const val StaticConfettiCount = 14
private const val StaticConfettiMillis = 500f

private val ConfettiColors = listOf(
    OwlaColors.DangerBase, OwlaColors.SecondaryBase, OwlaColors.AccentBase, OwlaColors.ConfettiBlue,
)

/** [lift] is in dp above the ground, [tilt] in degrees. */
internal data class OwlaCelebrationPose(
    val scaleX: Float = 1f,
    val scaleY: Float = 1f,
    val tilt: Float = 0f,
    val lift: Float = 0f,
)

private class Hop(val start: Float, val height: Float, val tilt: Float)

private const val HopMillis = 460f
private const val CrouchMillis = 130f
private const val LandingMillis = 190f
private val Hops = listOf(Hop(720f, 18f, -4f), Hop(1_480f, 16f, 4f), Hop(2_240f, 14f, -3f))

/** Pose of the opening at [millis]. It starts small and ends exactly at rest, where the slow bounce takes over. */
internal fun celebrationPose(millis: Float): OwlaCelebrationPose {
    if (millis < CelebrationEntranceMillis) {
        val seconds = millis / 1_000f
        // Damped spring from 60% to 100% with one small overshoot. Owla stays opaque to hide the confetti behind.
        val scale = 1f - 0.4f * exp(-9f * seconds) * cos(13f * seconds)
        return OwlaCelebrationPose(scale, scale)
    }
    for (hop in Hops) {
        val airborne = (millis - hop.start) / HopMillis
        val crouch = 1f + (millis - hop.start) / CrouchMillis
        val landing = (millis - hop.start - HopMillis) / LandingMillis
        when {
            airborne in 0f..1f -> {
                val arc = 4f * airborne * (1f - airborne)
                val stretch = 0.05f * abs(cos(PI.toFloat() * airborne)) * arcEdge(airborne)
                return OwlaCelebrationPose(
                    scaleX = 1f - stretch * 0.7f, scaleY = 1f + stretch,
                    tilt = hop.tilt * sin(PI.toFloat() * airborne), lift = hop.height * arc,
                )
            }
            crouch in 0f..1f -> return squash(0.05f * sin(PI.toFloat() * crouch))
            landing in 0f..1f -> return squash(0.07f * sin(PI.toFloat() * landing))
        }
    }
    return OwlaCelebrationPose()
}

/** Zero on the ground, so the stretch joins the crouch and the landing without a jump. */
private fun arcEdge(progress: Float): Float = (min(progress, 1f - progress) / 0.15f).coerceIn(0f, 1f)

private fun squash(amount: Float) = OwlaCelebrationPose(scaleX = 1f + amount * 0.8f, scaleY = 1f - amount)

/** Position as a share of the available reach, plus the later drift in dp. */
internal data class ConfettiPoint(
    val x: Float, val y: Float, val sway: Float, val fall: Float, val rotation: Float, val flip: Float,
)

internal class ConfettiPiece(
    val x: Float, val y: Float, val length: Float, val bend: Float,
    private val fallSpeed: Float, private val rotation: Float, private val spin: Float, private val phase: Float,
) {
    fun at(millis: Float): ConfettiPoint {
        val seconds = millis / 1_000f
        val burst = 1f - exp(-6f * seconds)
        return ConfettiPoint(
            x = x * burst, y = y * burst,
            sway = 5f * sin(2.6f * seconds + phase) * burst,
            fall = fallSpeed * (seconds - 0.35f).coerceAtLeast(0f),
            rotation = rotation + spin * seconds,
            // The strip turns over while it falls, but never becomes an invisible line.
            flip = 0.35f + 0.65f * abs(cos(2.2f * seconds + phase)),
        )
    }
}

internal fun confettiAlpha(millis: Float): Float = ((CelebrationMillis - 100f - millis) / 1_000f).coerceIn(0f, 1f)

/** Pieces are spread around Owla; a fixed seed keeps previews and screenshots stable. */
internal fun confettiPieces(count: Int, random: Random = Random(21)): List<ConfettiPiece> = List(count) { index ->
    val angle = 2f * PI.toFloat() * (index + random.nextFloat() * 0.7f) / count
    val reach = 0.55f + random.nextFloat() * 0.45f
    ConfettiPiece(
        x = cos(angle) * reach, y = sin(angle) * reach,
        length = 9f + random.nextFloat() * 5f,
        bend = (3f + random.nextFloat() * 4f) * if (random.nextBoolean()) 1f else -1f,
        fallSpeed = 14f + random.nextFloat() * 20f,
        rotation = random.nextFloat() * 360f,
        spin = (60f + random.nextFloat() * 100f) * if (random.nextBoolean()) 1f else -1f,
        phase = random.nextFloat() * 2f * PI.toFloat(),
    )
}

@PreviewLightDark
@Composable
private fun OwlaCelebrationPreview() {
    English_Learning_AppTheme { OwlaCelebration(celebrationKey = "preview") }
}
