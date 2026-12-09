package com.nhom21.english_learning_app.features.round.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaHeaderLogo
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.ProgressPillTone
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.RoundColors
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlinx.coroutines.withTimeoutOrNull

@Composable
internal fun round5Colors(): RoundColors {
    val deepTeal = Color(0xFF036268)
    val colors = roundColors().copy(
        primaryFace = OwlaColors.PrimaryShadow,
        primaryBase = deepTeal,
        primaryLabel = Color.White,
    )
    if (isSystemInDarkTheme()) return colors
    return colors.copy(
        background = lerp(OwlaColors.LightSurface, OwlaColors.SecondaryBase, 0.10f),
        surface = lerp(OwlaColors.LightSurface, OwlaColors.SecondaryBase, 0.03f),
        ink = lerp(OwlaColors.LightTextPrimary, deepTeal, 0.25f),
        accentInk = deepTeal,
    )
}

@Composable
internal fun Round5Header(
    number: Int,
    total: Int,
    stars: Int?,
    onExit: () -> Unit,
    repairCaption: String? = null,
    completed: Int = number - 1,
    progressTotal: Int = total,
) {
    val colors = roundColors()
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        RoundCloseButton(onExit)
        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                OwlaHeaderLogo(Modifier.size(24.dp))
                Text(
                    if (repairCaption == null) stringResource(R.string.round5_header, number, total)
                    else stringResource(R.string.round5_repair_title),
                    Modifier.semantics { heading() },
                    style = OwlaType.h2,
                    color = colors.accentInk,
                    textAlign = TextAlign.Center,
                )
            }
            ProgressPill(
                completed = completed,
                total = progressTotal,
                caption = repairCaption,
                stars = stars,
                tone = ProgressPillTone.Secondary,
            )
        }
    }
}

@Composable
internal fun Round5Page(
    title: String,
    actions: @Composable ColumnScope.() -> Unit,
    contentSpacing: Dp = 12.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = roundColors()
    Box(
        Modifier.fillMaxSize().background(colors.background).safeDrawingPadding(),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(Modifier.widthIn(max = 480.dp).fillMaxSize().padding(horizontal = 16.dp, vertical = 8.dp)) {
            Text(
                title, Modifier.fillMaxWidth().semantics { heading() },
                style = OwlaType.h2, color = colors.accentInk, textAlign = TextAlign.Center,
            )
            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(vertical = 12.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(contentSpacing, Alignment.CenterVertically),
                content = content,
            )
            Column(verticalArrangement = Arrangement.spacedBy(8.dp), content = actions)
        }
    }
}

@Composable
internal fun Round5Fact(label: String, highlight: Boolean = false) {
    val colors = roundColors()
    val tint = if (highlight) OwlaColors.SecondaryBase else colors.primaryFace
    Text(
        label,
        Modifier.fillMaxWidth().background(lerp(colors.surface, tint, 0.13f), RoundedCornerShape(12.dp))
            .padding(horizontal = 12.dp, vertical = 6.dp),
        style = OwlaType.body, color = colors.ink, textAlign = TextAlign.Center,
    )
}

@Composable
internal fun Round5Artwork(
    expression: OwlaExpression,
    chest: Boolean = false,
    pencil: Boolean = false,
    celebrationMillis: Int = 0,
) {
    val inspecting = LocalInspectionMode.current
    var played by rememberSaveable { mutableStateOf(false) }
    var playing by remember { mutableStateOf(false) }
    val animation = remember { Animatable(0f) }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) {
        if (celebrationMillis > 0) played = true
        playing = false
    }
    LaunchedEffect(celebrationMillis) {
        if (played || inspecting || celebrationMillis <= 0) return@LaunchedEffect
        played = true
        if ((coroutineContext[MotionDurationScale]?.scaleFactor ?: 1f) <= 0f) return@LaunchedEffect
        playing = true
        try {
            withTimeoutOrNull(celebrationMillis.toLong()) {
                animation.animateTo(1f, tween(celebrationMillis, easing = LinearEasing))
            }
        } finally {
            playing = false
        }
    }

    val skip = stringResource(R.string.round5_skip_celebration)
    Box(
        Modifier.size(width = 212.dp, height = 144.dp)
            .then(if (playing) Modifier.clickable(onClickLabel = skip) { playing = false } else Modifier),
        contentAlignment = Alignment.Center,
    ) {
        OwlaMascot(expression, Modifier.size(144.dp), animationsEnabled = false)
        if (chest) {
            Image(
                painterResource(R.drawable.ic_reward_chest), null,
                Modifier.align(Alignment.BottomEnd).padding(end = 12.dp).size(50.dp),
            )
        }
        if (pencil) {
            Icon(
                Icons.Rounded.Edit, null,
                Modifier.align(Alignment.CenterEnd).padding(end = 28.dp).size(34.dp),
                tint = OwlaColors.SecondaryShadow,
            )
        }
        if (playing) {
            val confetti = listOf(OwlaColors.SecondaryBase, OwlaColors.PrimaryBase, OwlaColors.AccentBase)
            Canvas(Modifier.fillMaxSize()) {
                val progress = animation.value
                repeat(18) { index ->
                    val x = ((index * 37 % 97) / 96f) * size.width
                    val y = size.height * (0.12f + (index * 19 % 33) / 100f + progress * 0.47f)
                    drawCircle(
                        confetti[index % confetti.size].copy(alpha = 1f - progress),
                        radius = if (index % 3 == 0) 3.dp.toPx() else 2.dp.toPx(),
                        center = Offset(x, y),
                    )
                }
            }
        }
    }
}
