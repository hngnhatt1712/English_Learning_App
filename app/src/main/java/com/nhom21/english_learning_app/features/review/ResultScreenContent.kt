package com.nhom21.english_learning_app.features.review

import androidx.compose.ui.res.pluralStringResource
import android.os.SystemClock
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.feedback.FeedbackEffect
import com.nhom21.english_learning_app.core.feedback.FeedbackEvent
import com.nhom21.english_learning_app.core.feedback.StarFeedback
import com.nhom21.english_learning_app.core.ui.components.CelebrationEntranceMillis
import com.nhom21.english_learning_app.core.ui.components.OwlaCelebration
import com.nhom21.english_learning_app.core.ui.components.OwlaCelebrationHeadroom
import com.nhom21.english_learning_app.core.ui.components.OwlaCelebrationSize
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaMotionActive
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaSystemMotionEnabled
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.LocalRoundColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlin.math.floor

internal class ResultExtraAction(val label: String, val onClick: () -> Unit)

/** Lets the learner return to mistakes that are still open. Null when nothing is left to fix. */
@Composable
internal fun repairExtraAction(repaired: Int, total: Int, onRepair: () -> Unit): ResultExtraAction? {
    val label = stringResource(R.string.round3_repair_action)
    return if (repaired < total) ResultExtraAction(label, onRepair) else null
}

/**
 * The only layout for the result of a Round or a Quiz: Owla, title, three cards, fixed buttons.
 * Callers pass data and callbacks. A null [onRetry] means that the attempt cannot be repeated from here.
 * [extra] is for a function that belongs to one kind of result, such as reviewing the answers.
 */
@Composable
internal fun ResultScreenContent(
    state: ResultUiState,
    onContinue: () -> Unit,
    onRetry: (() -> Unit)?,
    modifier: Modifier = Modifier,
    onBackToLesson: () -> Unit = onContinue,
    extra: ResultExtraAction? = null,
) {
    // Rounds 4 and 5 bring their own play palette; every result uses the app palette instead.
    CompositionLocalProvider(LocalRoundColors provides null) {
        FeedbackEffect(if (state.passed) FeedbackEvent.Pass else FeedbackEvent.Fail, state.id)
        val colors = roundColors()
        val tapGuard = remember(state.id) { ResultTapGuard(SystemClock::uptimeMillis) }
        // Saved here and not in the children: turning the phone moves them to another place in the layout,
        // which would lose their own saved state and play everything again.
        var introShown by rememberSaveable(state.id) { mutableStateOf(false) }
        LaunchedEffect(state.id) { introShown = true }
        BoxWithConstraints(
            modifier.fillMaxSize().background(colors.background).safeDrawingPadding(),
            contentAlignment = Alignment.TopCenter,
        ) {
            // Measured from the whole page, not from the space above the buttons: the content then keeps
            // the same place on every result, with one button or with two.
            val sideBySide = maxWidth > maxHeight && maxWidth >= 560.dp
            // On a low screen Owla gives way first, so that the title and the numbers fit above two buttons.
            val owlaSize = (if (sideBySide) maxHeight * 0.4f else maxHeight - 408.dp)
                .coerceIn(88.dp, OwlaCelebrationSize)
            val topSpace = ((maxHeight - 600.dp) * 0.3f).coerceIn(0.dp, 96.dp)
            val gap = if (maxHeight < 640.dp) 12.dp else 24.dp
            Column(Modifier.widthIn(max = if (sideBySide) 720.dp else 480.dp).fillMaxSize()) {
                Column(
                    Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())
                        .padding(start = 16.dp, top = topSpace, end = 16.dp, bottom = 12.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(gap),
                ) {
                    val details: @Composable () -> Unit = {
                        ResultHeadline(state)
                        ResultStats(state, playIntro = !introShown)
                        extra?.let {
                            TextButton({ tapGuard.run(it.onClick) }, Modifier.heightIn(min = 48.dp)) {
                                Text(it.label, style = OwlaType.button, color = colors.accentInk)
                            }
                        }
                    }
                    if (sideBySide) {
                        // A phone on its side is too low for a stack: the cards would start below the fold.
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Box(Modifier.weight(0.8f), Alignment.Center) { ResultOwla(state, owlaSize, playIntro = !introShown) }
                            Column(
                                Modifier.weight(1.2f),
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.spacedBy(gap),
                            ) { details() }
                        }
                    } else {
                        ResultOwla(state, owlaSize, playIntro = !introShown)
                        details()
                    }
                }
                ResultButtons(state.buttons(onRetry != null), sideBySide) { button ->
                    tapGuard.run {
                        when (button) {
                            ResultButton.Continue -> onContinue()
                            ResultButton.BackToLesson -> onBackToLesson()
                            ResultButton.Retry, ResultButton.RetryForStars -> onRetry?.invoke()
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ResultButtons(buttons: List<ResultButton>, sideBySide: Boolean, onClick: (ResultButton) -> Unit) {
    val modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)
    val button: @Composable (ResultButton, Modifier) -> Unit = { button, size ->
        val label = stringResource(button.label)
        if (button == buttons.first()) RoundPrimaryButton(label, { onClick(button) }, size)
        else RoundNeutralButton(label, { onClick(button) }, size)
    }
    if (sideBySide) {
        Row(modifier, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            buttons.reversed().forEach { button(it, Modifier.weight(1f)) }
        }
    } else {
        Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
            buttons.forEach { button(it, Modifier) }
        }
    }
}

private val ResultButton.label: Int
    get() = when (this) {
        ResultButton.Continue -> R.string.round3_continue
        ResultButton.RetryForStars -> R.string.round5_retry_stars
        ResultButton.Retry -> R.string.round5_retry
        ResultButton.BackToLesson -> R.string.round_back_to_lesson
    }

@Composable
private fun ResultOwla(state: ResultUiState, size: Dp, playIntro: Boolean) {
    if (state.passed) {
        OwlaCelebration(state.id, owlaSize = size, playIntro = playIntro)
    } else {
        // Same height as the celebration, so the title and the cards stay in place.
        OwlaMascot(
            OwlaExpression.Idle, Modifier.padding(top = OwlaCelebrationHeadroom).size(size),
            animationsEnabled = false, halo = false,
        )
    }
}

@Composable
private fun ResultHeadline(state: ResultUiState) {
    val colors = roundColors()
    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            stringResource(when {
                state.kind == ResultKind.Quiz -> R.string.result_quiz_complete
                state.passed -> R.string.result_round_complete
                else -> R.string.result_keep_trying
            }),
            Modifier.semantics { heading() },
            style = OwlaType.display, color = colors.accentInk, textAlign = TextAlign.Center,
        )
        state.requiredPercent?.let {
            Text(
                stringResource(R.string.result_required_percent, it),
                style = OwlaType.body, color = colors.ink, textAlign = TextAlign.Center,
            )
        }
    }
}

private class ResultStat(
    val tone: ResultStatTone,
    val label: String,
    val spoken: String,
    val final: String,
    /** Text at a share from 0 to 1 of the count-up. */
    val running: (Float) -> String,
)

@Composable
private fun resultStats(state: ResultUiState): List<ResultStat> {
    val unknown = stringResource(R.string.result_unknown)
    val percent = state.scorePercent?.let(::formatResultPercent)
    return listOf(
        ResultStat(
            ResultStatTone.Accuracy, stringResource(R.string.result_accuracy),
            spoken = percent?.let { stringResource(R.string.result_accuracy_spoken, it) }
                ?: stringResource(R.string.result_accuracy_unknown),
            final = percent?.let { "$it%" } ?: unknown,
        ) { share -> state.scorePercent?.let { "${floor(it * share).toInt()}%" } ?: unknown },
        ResultStat(
            ResultStatTone.Streak, stringResource(R.string.result_streak),
            spoken = state.streakDays?.let { pluralStringResource(R.plurals.result_streak_spoken, it, it) }
                ?: stringResource(R.string.result_streak_unknown),
            final = state.streakDays?.toString() ?: unknown,
        ) { share -> state.streakDays?.countUp(share) ?: unknown },
        when (val tally = state.tally) {
            is ResultTally.Stars -> ResultStat(
                ResultStatTone.Stars, stringResource(R.string.result_stars),
                spoken = stringResource(R.string.result_stars_spoken, tally.count, MaxStars),
                final = tally.count.toString(),
            ) { share -> tally.count.countUp(share) }
            is ResultTally.CorrectAnswers -> ResultStat(
                ResultStatTone.CorrectAnswers, stringResource(R.string.result_correct),
                spoken = stringResource(R.string.result_correct_spoken, tally.correct, tally.total),
                final = "${tally.correct}/${tally.total}",
            ) { share -> "${tally.correct.countUp(share)}/${tally.total}" }
        },
    )
}

private fun Int.countUp(share: Float): String = floor(this * share).toInt().toString()

private const val CardGapMillis = 120
private const val CardEnterMillis = 220
private const val CountUpMillis = 650

/** The cards enter from left to right after Owla, then each number counts up. [playIntro] is read once per result. */
@Composable
private fun ResultStats(state: ResultUiState, playIntro: Boolean) {
    val stats = resultStats(state)
    val start = if (state.passed) CelebrationEntranceMillis else CardGapMillis
    val end = (start + CardGapMillis * stats.lastIndex + CardEnterMillis + CountUpMillis).toFloat()
    val motionEnabled = rememberOwlaSystemMotionEnabled()
    val moving = rememberOwlaMotionActive(Lifecycle.State.STARTED)
    val withIntro = remember(state.id) { playIntro }
    var played by rememberSaveable(state.id) { mutableStateOf(!withIntro) }
    val clock = remember(state.id) { Animatable(if (played || !motionEnabled) end else 0f) }
    LaunchedEffect(state.id, moving, motionEnabled) {
        when {
            played || !motionEnabled -> {
                played = true
                clock.snapTo(end)
            }
            moving -> {
                played = true
                clock.animateTo(end, tween(end.toInt(), easing = LinearEasing))
            }
        }
    }

    val starsShown by remember(clock, start) {
        derivedStateOf { clock.value >= start + CardGapMillis * 2 }
    }
    (state.tally as? ResultTally.Stars)?.takeIf { starsShown && withIntro }?.let { StarFeedback(it.count, state.id) }

    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val gap = 8.dp
        val measurer = rememberTextMeasurer()
        val density = LocalDensity.current
        // One size for all three cards, so a long label never breaks or looks smaller than its neighbours.
        val textWidth = with(density) { ((maxWidth - gap * stats.lastIndex) / stats.size - 12.dp).roundToPx() }
        val labelStyle = remember(measurer, density, textWidth, stats.map { it.label }) {
            measurer.fit(stats.map { it.label }, ResultStatLabelStyle, textWidth)
        }
        val numberStyle = remember(measurer, density, textWidth, stats.map { it.final }) {
            measurer.fit(stats.map { it.final }, ResultStatNumberStyle, textWidth)
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(gap)) {
            stats.forEachIndexed { index, stat ->
                val cardStart = start + CardGapMillis * index
                val text by remember(clock, stat.final) {
                    derivedStateOf {
                        val share = LinearOutSlowInEasing.transform(
                            clock.shareOf(cardStart + CardEnterMillis, CountUpMillis),
                        )
                        if (share >= 1f) stat.final else stat.running(share)
                    }
                }
                ResultStatCard(
                    stat.tone, stat.label, { text }, stat.spoken, labelStyle, numberStyle,
                    Modifier.weight(1f).graphicsLayer {
                        val shown = LinearOutSlowInEasing.transform(clock.shareOf(cardStart, CardEnterMillis))
                        alpha = shown
                        translationY = 16.dp.toPx() * (1f - shown)
                    },
                )
            }
        }
    }
}

private fun Animatable<Float, *>.shareOf(start: Int, duration: Int): Float =
    ((value - start) / duration).coerceIn(0f, 1f)

/** Largest size, up to [style], at which every text stays on one line. */
private fun TextMeasurer.fit(texts: List<String>, style: TextStyle, maxWidth: Int): TextStyle {
    var fitted = style
    // Font scaling is not linear on recent Android versions, so check the result again.
    repeat(4) {
        val widest = texts.maxOf { measure(it, fitted, softWrap = false, maxLines = 1).size.width }
        if (widest <= maxWidth || widest == 0) return fitted
        fitted = fitted.copy(fontSize = fitted.fontSize * (maxWidth * 0.98f / widest))
    }
    return fitted
}
