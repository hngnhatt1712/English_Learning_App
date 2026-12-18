package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.currentStateAsState
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

internal enum class StreakBadgeState { NoStreak, Active, LearnedToday }

internal fun streakBadgeState(days: Int, learnedToday: Boolean): StreakBadgeState = when {
    days <= 0 -> StreakBadgeState.NoStreak
    learnedToday -> StreakBadgeState.LearnedToday
    else -> StreakBadgeState.Active
}

internal fun shouldCelebrateStreak(previous: Int, days: Int, wasLearnedToday: Boolean, learnedToday: Boolean) =
    days > previous || (days > 0 && days == previous && learnedToday && !wasLearnedToday)

@Composable
fun StreakBadge(
    streak: Int,
    learnedToday: Boolean,
    modifier: Modifier = Modifier,
) {
    val state = streakBadgeState(streak, learnedToday)
    val colors = roundColors()
    val lifecycle by LocalLifecycleOwner.current.lifecycle.currentStateAsState()
    val resumed = lifecycle.isAtLeast(Lifecycle.State.RESUMED)
    val motionEnabled = rememberOwlaSystemMotionEnabled()
    var previousDays by rememberSaveable { mutableStateOf(streak) }
    var wasLearnedToday by rememberSaveable { mutableStateOf(learnedToday) }
    var countFrom by remember { mutableIntStateOf(streak) }
    val countProgress = remember { Animatable(1f) }
    val flameScale = remember { Animatable(1f) }

    LaunchedEffect(streak, learnedToday, resumed, motionEnabled) {
        countProgress.snapTo(1f)
        flameScale.snapTo(1f)
        // Keep a pending change through the navigation transition. Consume it at most once.
        if (!resumed && motionEnabled) return@LaunchedEffect

        val from = previousDays
        val celebrate = resumed && motionEnabled &&
            shouldCelebrateStreak(from, streak, wasLearnedToday, learnedToday)
        previousDays = streak
        wasLearnedToday = learnedToday
        if (celebrate) {
            launch {
                flameScale.animateTo(1.16f, tween(100, easing = FastOutSlowInEasing))
                flameScale.animateTo(1f, tween(180, easing = FastOutSlowInEasing))
            }
            if (streak > from) {
                countFrom = from
                countProgress.snapTo(0f)
                countProgress.animateTo(1f, tween(420, easing = FastOutSlowInEasing))
            }
        }
    }

    val label = when (state) {
        StreakBadgeState.NoStreak -> stringResource(R.string.streak_badge_empty)
        StreakBadgeState.Active -> pluralStringResource(R.plurals.streak_badge_days, streak, streak)
        StreakBadgeState.LearnedToday -> pluralStringResource(R.plurals.streak_badge_today, streak, streak)
    }
    val highlighted = state == StreakBadgeState.LearnedToday
    val flame = if (state == StreakBadgeState.NoStreak) colors.ink.copy(alpha = 0.55f) else Color.Unspecified
    val displayedCount = if (resumed && motionEnabled && streak == previousDays && countProgress.value < 1f) {
        (countFrom + (streak.toDouble() - countFrom) * countProgress.value).roundToInt()
    } else streak

    Surface(
        modifier = modifier.clearAndSetSemantics { contentDescription = label },
        shape = CircleShape,
        color = if (highlighted) lerp(colors.surface, OwlaColors.AccentBase, 0.20f) else colors.surface,
        border = BorderStroke(2.dp, if (highlighted) OwlaColors.AccentShadow else colors.border),
    ) {
        Row(
            Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                painterResource(R.drawable.ic_streak),
                contentDescription = null,
                tint = flame,
                modifier = Modifier.size(20.dp).graphicsLayer {
                    scaleX = flameScale.value
                    scaleY = flameScale.value
                },
            )
            Text(displayedCount.toString(), style = OwlaType.h2, color = colors.ink)
            if (highlighted) {
                Icon(Icons.Filled.Check, contentDescription = null, tint = colors.ink, modifier = Modifier.size(16.dp))
            }
        }
    }
}
