package com.nhom21.english_learning_app.features.round.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.keyframes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.ProgressBarRangeInfo
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.progressBarRangeInfo
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.RewardStar
import com.nhom21.english_learning_app.core.ui.components.progressPillFraction
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaMotionActive
import com.nhom21.english_learning_app.core.ui.components.rememberProgressPillMotion
import com.nhom21.english_learning_app.features.round.RoundStarMarks
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlinx.coroutines.launch

/**
 * Progress bar of every round, with one star on each score mark.
 *
 * The fill counts finished items while the stars follow the score of the current run, so the fill
 * can pass a star that stays grey. The fill is never yellow, or earned stars would vanish into it.
 */
@Composable
internal fun RoundStarProgressBar(
    completed: Int,
    total: Int,
    stars: Int,
    modifier: Modifier = Modifier,
    caption: String? = null,
    isRepair: Boolean = false,
) {
    val colors = roundColors()
    val description = stringResource(R.string.round_progress_description, completed, total, stars)
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        BoxWithConstraints(
            Modifier.fillMaxWidth().height(24.dp).clearAndSetSemantics {
                contentDescription = description
                progressBarRangeInfo = ProgressBarRangeInfo(progressPillFraction(completed, total), 0f..1f)
            },
        ) {
            // The 70% and 80% marks are a tenth of the track apart, so the star shrinks on narrow screens.
            val starSize = min(24.dp, maxWidth * 0.095f)
            // Half a star of room at the end keeps the 100% star whole.
            val track = maxWidth - starSize / 2
            ProgressPill(
                completed, total, caption = null,
                modifier = Modifier.align(Alignment.CenterStart).width(track),
                fillColor = if (isRepair) lerp(colors.ink, colors.surface, 0.35f) else null,
            )
            val earned = rememberStarMotion(stars)
            RoundStarMarks.forEachIndexed { index, mark ->
                Box(
                    Modifier.align(Alignment.CenterStart)
                        .offset(x = track * (mark / 100f) - starSize / 2).size(starSize),
                ) {
                    RewardStar(
                        earned = false, Modifier.fillMaxSize(),
                        emptyFill = lerp(colors.border, colors.ink, 0.28f),
                        emptyOutline = lerp(colors.border, colors.ink, 0.60f),
                        halo = colors.surface,
                    )
                    RewardStar(
                        earned = true,
                        Modifier.fillMaxSize().graphicsLayer {
                            val shown = earned[index].value
                            scaleX = shown
                            scaleY = shown
                            alpha = shown.coerceIn(0f, 1f)
                        },
                        halo = colors.surface,
                    )
                }
            }
        }
        if (caption != null) Text(caption, style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.accentInk)
    }
}

/** Pops only stars gained while visible. A recreated screen starts from the current count and stays still. */
@Composable
private fun rememberStarMotion(stars: Int): List<Animatable<Float, *>> {
    val motion = rememberProgressPillMotion()
    val moving = rememberOwlaMotionActive()
    val shown = remember(motion) {
        // A replay can start below the count of the previous run; it must open grey, not fade out.
        val initial = minOf(motion.previousStars ?: stars, stars)
        RoundStarMarks.indices.map { Animatable(if (it < initial) 1f else 0f) }
    }
    LaunchedEffect(stars, moving, motion) {
        val previous = motion.previousStars ?: stars
        motion.previousStars = stars
        shown.forEachIndexed { index, star ->
            when {
                index >= stars -> star.snapTo(0f)
                moving && index >= previous -> launch {
                    star.animateTo(1f, keyframes {
                        durationMillis = 260
                        1.1f at 180
                    })
                }
                else -> star.snapTo(1f)
            }
        }
    }
    return shown
}
