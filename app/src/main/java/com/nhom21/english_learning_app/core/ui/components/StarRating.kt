package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.keyframes
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.StarBorder
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlinx.coroutines.launch

@Composable
internal fun StarRating(
    stars: Int,
    modifier: Modifier = Modifier,
    size: Dp = 36.dp,
    animate: Boolean = false,
) {
    val earned = stars.coerceIn(0, 3)
    val inspecting = LocalInspectionMode.current
    var played by rememberSaveable { mutableStateOf(false) }
    val scales = remember(earned, animate, inspecting) {
        List(earned) { Animatable(if (animate && !played && !inspecting) 0.65f else 1f) }
    }
    LaunchedEffect(scales, animate) {
        if (!animate || played || inspecting || scales.isEmpty()) return@LaunchedEffect
        played = true
        val motionScale = coroutineContext[MotionDurationScale]?.scaleFactor ?: 1f
        if (motionScale <= 0f) {
            scales.forEach { it.snapTo(1f) }
            return@LaunchedEffect
        }
        scales.forEachIndexed { index, scale ->
            launch {
                val delay = index * 150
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
        val star = painterResource(R.drawable.ic_star)
        repeat(3) { index ->
            val scale = scales.getOrNull(index)
            if (scale == null) {
                Icon(Icons.Outlined.StarBorder, null, Modifier.size(size), tint = roundColors().accentInk)
            } else {
                Image(star, null, Modifier.size(size).graphicsLayer {
                    scaleX = scale.value
                    scaleY = scale.value
                })
            }
        }
    }
}
