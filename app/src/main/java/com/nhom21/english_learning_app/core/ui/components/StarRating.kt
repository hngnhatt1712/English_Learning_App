package com.nhom21.english_learning_app.core.ui.components

import com.nhom21.english_learning_app.core.feedback.StarFeedback

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.keyframes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.tooling.preview.PreviewLightDark
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import com.nhom21.english_learning_app.R
import kotlinx.coroutines.launch

internal const val StarPopCadenceMillis = 150

@Composable
internal fun StarRating(
    stars: Int,
    modifier: Modifier = Modifier,
    size: Dp = 36.dp,
    animate: Boolean = false,
) {
    val earned = stars.coerceIn(0, 3)
    if (animate) StarFeedback(earned, earned, cadenceMillis = StarPopCadenceMillis.toLong())
    val motionEnabled = rememberOwlaSystemMotionEnabled()
    val moving = rememberOwlaMotionActive(Lifecycle.State.STARTED)
    var played by rememberSaveable { mutableStateOf(false) }
    val scales = remember(earned, animate) { List(earned) { Animatable(1f) } }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) { played = true }
    LaunchedEffect(scales, animate, moving, motionEnabled) {
        if (!moving) {
            if (!motionEnabled) played = true
            scales.forEach { it.snapTo(1f) }
            return@LaunchedEffect
        }
        if (!animate || played || scales.isEmpty()) return@LaunchedEffect
        played = true
        scales.forEach { it.snapTo(0.65f) }
        scales.forEachIndexed { index, scale ->
            launch {
                val delay = index * StarPopCadenceMillis
                scale.animateTo(1f, keyframes {
                    durationMillis = delay + 250
                    0.65f at delay using FastOutSlowInEasing
                    1.14f at delay + 110 using FastOutSlowInEasing
                })
            }
        }
    }

    val label = stringResource(R.string.round_result_stars, earned)
    Row(
        modifier.clearAndSetSemantics { contentDescription = label },
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        repeat(3) { index ->
            val scale = scales.getOrNull(index)
            RewardStar(
                earned = index < earned,
                modifier = Modifier.size(size).graphicsLayer {
                    val amount = if (moving) scale?.value ?: 1f else 1f
                    scaleX = amount
                    scaleY = amount
                },
            )
        }
    }
}

@PreviewLightDark
@Preview(name = "Stars at 130% font scale", fontScale = 1.3f)
@Composable
private fun StarRatingPreview() {
    English_Learning_AppTheme {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            repeat(4) { stars -> StarRating(stars, size = if (stars % 2 == 0) 24.dp else 54.dp) }
        }
    }
}
