package com.nhom21.english_learning_app.features.review

import com.nhom21.english_learning_app.core.feedback.FeedbackEffect
import com.nhom21.english_learning_app.core.feedback.FeedbackEvent

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaSystemMotionEnabled
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.core.ui.components.StarRating
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.features.round.components.Round5Artwork
import com.nhom21.english_learning_app.features.round.components.Round5Fact
import com.nhom21.english_learning_app.features.round.components.Round5Page
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.roundColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import kotlinx.coroutines.launch

@Composable
internal fun RoundResultScreen(
    resultId: Long,
    summary: String,
    stars: Int,
    actionLabel: String,
    onAction: () -> Unit,
    modifier: Modifier = Modifier,
    details: (@Composable () -> Unit)? = null,
    secondaryAction: (@Composable () -> Unit)? = null,
    passed: Boolean = true,
) {
    FeedbackEffect(if (passed) FeedbackEvent.Pass else FeedbackEvent.Fail, resultId)
    val colors = roundColors()
    BoxWithConstraints(modifier.fillMaxSize().background(colors.background).safeDrawingPadding()) {
        val availableHeight = maxHeight
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).heightIn(min = availableHeight)
                .padding(horizontal = 16.dp, vertical = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(20.dp, Alignment.CenterVertically)
        ) {
            OwlaMascot(OwlaExpression.Idle, Modifier.size(208.dp))
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text(
                    stringResource(R.string.round_complete),
                    style = OwlaType.display,
                    color = colors.accentInk,
                    textAlign = TextAlign.Center
                )
                Text(
                    summary,
                    style = OwlaType.body,
                    color = colors.ink,
                    textAlign = TextAlign.Center
                )
            }
            key(resultId) {
                StarRating(stars, size = 54.dp, animate = true)
            }
            details?.invoke()
            Column(
                modifier = Modifier.widthIn(max = 380.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                RoundPrimaryButton(actionLabel, onAction)
                secondaryAction?.invoke()
            }
        }
    }
}

@Composable
internal fun Round5ResultScreen(
    result: RoundResult,
    repaired: RepairedItems?,
    previousStreak: Int?,
    onContinue: () -> Unit,
    onRetry: (() -> Unit)?,
    onExit: () -> Unit,
) {
    val colors = roundColors()
    FeedbackEffect(if (result.passed) FeedbackEvent.Pass else FeedbackEvent.Fail, result)
    val facts = result.presentation(repaired?.count ?: 0, repaired?.total ?: 0)
    val celebrate = facts.stars == 3
    val expression = when {
        celebrate -> OwlaExpression.Celebrate
        facts.passed -> OwlaExpression.Happy
        else -> OwlaExpression.Encourage
    }
    Round5Page(
        title = stringResource(R.string.round5_result_title),
        contentSpacing = 8.dp,
        actions = {
            when {
                facts.passed -> RoundPrimaryButton(stringResource(R.string.round3_continue), onContinue)
                onRetry != null -> RoundPrimaryButton(stringResource(R.string.round5_retry), onRetry)
                else -> RoundPrimaryButton(stringResource(R.string.round_back_to_lesson), onExit)
            }
            if (onRetry != null) {
                when {
                    !facts.passed -> RoundNeutralButton(stringResource(R.string.round_back_to_lesson), onExit)
                    facts.stars < 3 -> RoundNeutralButton(stringResource(R.string.round5_retry_stars), onRetry)
                }
            }
        },
    ) {
        Round5Artwork(expression, celebrationMillis = if (celebrate) 1_000 else 0)
        Text(
            stringResource(if (facts.passed) R.string.round5_result_pass else R.string.round5_result_fail),
            style = OwlaType.h1, color = colors.ink, textAlign = TextAlign.Center,
        )
        Text(
            stringResource(R.string.round5_score, facts.score),
            style = OwlaType.display, color = colors.ink,
        )
        if (!facts.passed) {
            Round5Fact(stringResource(R.string.round5_pass_threshold, result.passThresholdPercent), highlight = true)
        }
        StarRating(facts.stars, animate = true)
        if (facts.isNewBest) Round5Fact(stringResource(R.string.round_result_new_best), highlight = true)
        if (!result.unlocks.nextRoundId.isNullOrBlank()) {
            Round5Fact(stringResource(R.string.round2_round_unlocked))
        }
        if (result.unlocks.topicCompleted) Round5Fact(stringResource(R.string.round2_topic_progress))
        if (result.unlocks.levelCompleted) Round5Fact(stringResource(R.string.round2_level_progress))
        if (!result.unlocks.nextTopicId.isNullOrBlank()) {
            Round5Fact(stringResource(R.string.round_result_topic_unlocked))
        }
        if (!result.unlocks.nextLevelId.isNullOrBlank()) {
            Round5Fact(stringResource(R.string.round_result_level_unlocked))
        }
        facts.streakDays?.let { Round5Streak(it, previousStreak) }
        facts.repaired?.let { Round5Fact(stringResource(R.string.round_repair_progress, it.count, it.total)) }
        Round5Fact(stringResource(R.string.round5_best_stars, result.bestStars))
        result.bestScorePercent?.let {
            Round5Fact(stringResource(R.string.lesson_best_score, formatRoundPercent(it)))
        }
    }
}

@Composable
private fun Round5Streak(days: Int, previous: Int?) {
    var played by rememberSaveable { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val motion = rememberOwlaSystemMotionEnabled()
    val count = remember(days, previous) {
        Animatable((streakCountUpStart(days, previous, played, motion) ?: days).toFloat())
    }
    LifecycleEventEffect(Lifecycle.Event.ON_STOP) {
        played = true
        scope.launch { count.snapTo(days.toFloat()) }
    }
    LaunchedEffect(days, previous, motion) {
        val start = streakCountUpStart(days, previous, played, motion)
        played = true
        if (start != null) {
            count.snapTo(start.toFloat())
            count.animateTo(days.toFloat(), tween(350))
        } else {
            count.snapTo(days.toFloat())
        }
    }
    Round5Fact(stringResource(R.string.round5_streak, if (motion) count.value.toInt() else days))
}
