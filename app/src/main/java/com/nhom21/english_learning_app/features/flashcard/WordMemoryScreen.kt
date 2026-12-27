package com.nhom21.english_learning_app.features.flashcard

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Event
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ChartDue
import com.nhom21.english_learning_app.core.ui.components.ChartToday
import com.nhom21.english_learning_app.core.ui.components.EmptyState
import com.nhom21.english_learning_app.core.ui.components.ForgettingCurveChart
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.MemoryMeter
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.ui.components.showUiError
import com.nhom21.english_learning_app.domain.model.MemoryDisplay
import com.nhom21.english_learning_app.domain.model.ReviewInterval
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.vietnamDate
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticeDimens
import com.nhom21.english_learning_app.ui.theme.practiceColors
import java.util.Locale

private val BodyMedium = OwlaType.body.copy(fontWeight = FontWeight.Medium)
private val SectionTitle = OwlaType.h2.copy(fontSize = 20.sp, lineHeight = 26.sp)
private val SmallText = OwlaType.caption.copy(fontSize = 14.sp, lineHeight = 20.sp)

@Composable
internal fun WordMemoryRoute(viewModel: WordMemoryViewModel, onBack: () -> Unit, onWordGone: (owner: String) -> Unit) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    LifecycleResumeEffect(viewModel) {
        viewModel.onResume()
        onPauseOrDispose {}
    }
    val goneFor = (state.content as? WordMemoryContent.NotFound)?.owner
    LaunchedEffect(goneFor) { goneFor?.let(onWordGone) }
    WordMemoryScreen(state, onBack, onRetry = viewModel::load)
}

@Composable
internal fun WordMemoryScreen(state: WordMemoryUiState, onBack: () -> Unit, onRetry: () -> Unit) {
    val colors = practiceColors()
    val snackbars = remember { SnackbarHostState() }
    val refreshFailed = stringResource(R.string.memory_refresh_error)
    val tryAgain = stringResource(R.string.flashcard_try_again)
    val retry by rememberUpdatedState(onRetry)
    LaunchedEffect(state.refreshError) {
        state.refreshError?.let { snackbars.showUiError(ErrorMapper.map(it), refreshFailed, tryAgain) { retry() } }
    }
    Column(Modifier.fillMaxSize().background(colors.background), horizontalAlignment = Alignment.CenterHorizontally) {
        Row(Modifier.widthIn(max = PracticeDimens.maxWidth).fillMaxWidth().padding(start = 4.dp, top = 8.dp, end = PracticeDimens.gutter),
            verticalAlignment = Alignment.CenterVertically) {
            IconButton(onBack, Modifier.heightIn(min = 48.dp)) {
                Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.flashcard_back), tint = colors.ink)
            }
            Text(stringResource(R.string.memory_title), Modifier.semantics { heading() }, style = SectionTitle, color = colors.ink)
        }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).widthIn(max = PracticeDimens.maxWidth).fillMaxWidth()
            .padding(PracticeDimens.gutter), verticalArrangement = Arrangement.spacedBy(PracticeDimens.itemGap)) {
            when (val content = state.content) {
                WordMemoryContent.Loading -> WordMemorySkeleton()
                is WordMemoryContent.Ready -> WordMemoryReady(content.details)
                is WordMemoryContent.NotFound -> EmptyState(
                    title = stringResource(R.string.memory_gone_title),
                    modifier = Modifier.padding(vertical = 24.dp),
                    description = stringResource(R.string.memory_gone_hint),
                    actionLabel = stringResource(R.string.flashcard_return_library),
                    onAction = onBack,
                    artSize = 160.dp,
                )
                // ErrorState has no English texts yet, so this screen brings its own.
                is WordMemoryContent.Error -> EmptyState(
                    title = stringResource(R.string.memory_error_title),
                    modifier = Modifier.padding(vertical = 24.dp),
                    description = stringResource(
                        if (content.type == ApiErrorType.NETWORK) R.string.memory_error_connection else R.string.memory_error_other),
                    actionLabel = tryAgain,
                    onAction = onRetry,
                    expression = OwlaExpression.Offline,
                    artSize = 160.dp,
                )
            }
        }
        // Below the content instead of over it.
        SnackbarHost(snackbars)
    }
}

@Composable
private fun ColumnScope.WordMemoryReady(details: WordMemoryDetails) {
    val colors = practiceColors()
    Column {
        Text(details.word, Modifier.semantics { heading() }, style = OwlaType.h1.copy(fontSize = 32.sp, lineHeight = 40.sp), color = colors.ink)
        Text(details.meaning, style = BodyMedium, color = colors.muted)
    }
    if (details.guess == MemoryGuess.FirstReview) {
        EmptyState(
            title = stringResource(R.string.memory_first_review_title),
            description = stringResource(R.string.memory_first_review_hint),
            expression = OwlaExpression.Encourage,
        )
        return
    }
    if (details.guess != null || details.display != null) MemoryCard {
        details.guess?.let { GuessText(it) }
        details.display?.let { MemoryMeter(it, barSize = DpSize(120.dp, 16.dp)) }
    }
    details.chart?.let { chart ->
        MemoryCard {
            Text(stringResource(R.string.memory_chart_title), Modifier.semantics { heading() }, style = SectionTitle, color = colors.ink)
            WordMemoryChart(chart, details)
        }
    }
    // The meter above already says the same words.
    details.schedule?.takeUnless { it == ReviewSchedule.AgainToday && details.display == MemoryDisplay.ReviewToday }?.let { schedule ->
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.Event, null, tint = colors.muted)
            Text(schedule.text(), style = BodyMedium.copy(fontWeight = FontWeight.SemiBold), color = colors.ink)
        }
    }
    if (details.chart != null || details.stabilityDays != null || details.history.isNotEmpty()) Details(details)
}

@Composable
private fun MemoryCard(content: @Composable ColumnScope.() -> Unit) {
    val colors = practiceColors()
    Surface(color = colors.surface, border = BorderStroke(2.dp, colors.border), shape = RoundedCornerShape(PracticeDimens.corner)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

@Composable
private fun GuessText(guess: MemoryGuess) {
    val number = (guess as? MemoryGuess.Percent)?.let { stringResource(R.string.memory_percent, it.value) }
    val sentence = when (guess) {
        MemoryGuess.FirstReview -> stringResource(R.string.memory_first_review_hint)
        MemoryGuess.ReviewToday -> stringResource(R.string.memory_guess_review_today)
        MemoryGuess.Unavailable -> stringResource(R.string.memory_guess_unavailable)
        is MemoryGuess.Percent -> stringResource(if (guess.due) R.string.memory_guess_due else R.string.memory_guess, number.orEmpty())
    }
    Text(buildAnnotatedString {
        append(sentence)
        val start = number?.let(sentence::indexOf) ?: -1
        if (start >= 0) addStyle(SpanStyle(fontWeight = FontWeight.Bold, fontSize = 24.sp), start, start + number!!.length)
    }, style = OwlaType.body.copy(fontWeight = FontWeight.SemiBold, fontSize = 18.sp, lineHeight = 28.sp), color = practiceColors().ink)
}

@Composable
private fun WordMemoryChart(chart: WordMemoryChart, details: WordMemoryDetails) {
    val today = chart.today?.let { point ->
        ChartToday(point.day, point.retrievability, when {
            point.percent == null -> stringResource(R.string.memory_review_today)
            point.day == chart.dueDay -> stringResource(R.string.memory_chart_today_due, point.percent)
            else -> stringResource(R.string.memory_chart_today, point.percent)
        })
    }
    val due = chart.dueDay?.let { day ->
        // Today's label already covers both when they fall on the same day.
        ChartDue(day, stringResource(R.string.memory_chart_due).takeUnless { day == chart.today?.day })
    }
    ForgettingCurveChart(
        segments = remember(chart) { listOf(chart.curve) },
        targetRetention = chart.targetRetention,
        axisTitle = stringResource(R.string.memory_chart_axis),
        description = details.spokenChart(),
        today = today,
        due = due,
    )
}

/** Built from the same values as the visible texts, so the two can never disagree. */
@Composable
private fun WordMemoryDetails.spokenChart(): String {
    val title = stringResource(R.string.memory_chart_spoken)
    val guess = (guess as? MemoryGuess.Percent)?.let { stringResource(R.string.memory_chart_spoken_today, it.value) }
    val schedule = when (schedule) {
        null -> null
        ReviewSchedule.AgainToday -> stringResource(R.string.memory_chart_spoken_review_today)
        ReviewSchedule.Today -> stringResource(R.string.memory_chart_spoken_due_today)
        is ReviewSchedule.In -> pluralStringResource(R.plurals.memory_chart_spoken_due_in, schedule.days, schedule.days)
        is ReviewSchedule.Overdue -> pluralStringResource(R.plurals.memory_chart_spoken_overdue, schedule.days, schedule.days)
    }
    return listOfNotNull(title, guess, schedule).joinToString(" ")
}

@Composable
private fun ReviewSchedule.text(): String = when (this) {
    ReviewSchedule.AgainToday -> stringResource(R.string.memory_review_today)
    ReviewSchedule.Today -> stringResource(R.string.memory_due_today)
    is ReviewSchedule.Overdue -> pluralStringResource(R.plurals.memory_overdue, days, days)
    is ReviewSchedule.In -> {
        val date = nextReviewAt?.let { dateText(it) }
        if (date == null) pluralStringResource(R.plurals.memory_due_in, days, days)
        else pluralStringResource(R.plurals.memory_due_in_on, days, days, date)
    }
}

/** For parents: closed until asked for, and still open after a rotation. */
@Composable
private fun Details(details: WordMemoryDetails) {
    val colors = practiceColors()
    var open by rememberSaveable { mutableStateOf(false) }
    val state = stringResource(if (open) R.string.memory_details_open else R.string.memory_details_closed)
    MemoryCard {
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).clickable(role = Role.Button) { open = !open }
            .semantics { stateDescription = state }.heightIn(min = 48.dp),
            horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text(stringResource(R.string.memory_details), Modifier.weight(1f), style = SectionTitle, color = colors.ink)
            Icon(if (open) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore, null, tint = colors.ink)
        }
        if (!open) return@MemoryCard
        details.stabilityDays?.let { days ->
            Measure(stringResource(R.string.memory_stability),
                if (days == 0) stringResource(R.string.memory_stability_short) else pluralStringResource(R.plurals.memory_stability_days, days, days),
                if (days == 0) stringResource(R.string.memory_stability_short_hint) else pluralStringResource(R.plurals.memory_stability_hint, days, days))
        }
        details.difficulty?.let { difficulty ->
            Measure(stringResource(R.string.memory_difficulty),
                stringResource(R.string.memory_difficulty_value, String.format(textLocale(), "%.1f", difficulty)),
                stringResource(R.string.memory_difficulty_hint))
        }
        if (details.stabilityDays != null) HorizontalDivider(thickness = 2.dp, color = colors.border)
        Text(stringResource(R.string.memory_history), Modifier.semantics { heading() }, style = SectionTitle, color = colors.ink)
        if (details.history.isEmpty()) Text(stringResource(R.string.memory_history_empty), style = BodyMedium, color = colors.muted)
        details.history.forEach { HistoryRow(it) }
    }
}

/** Name, value and explanation are one stop for accessibility services. */
@Composable
private fun Measure(name: String, value: String, hint: String) {
    val colors = practiceColors()
    Column(Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(name, style = BodyMedium, color = colors.ink)
            Text(value, style = BodyMedium.copy(fontWeight = FontWeight.Bold), color = colors.ink)
        }
        Text(hint, style = SmallText, color = colors.muted)
    }
}

@Composable
private fun HistoryRow(entry: MemoryHistoryEntry) {
    val colors = practiceColors()
    val rating = when (entry.rating) {
        ReviewedRating.AGAIN -> R.string.flashcard_again
        ReviewedRating.HARD -> R.string.flashcard_hard
        ReviewedRating.GOOD -> R.string.flashcard_good
        ReviewedRating.EASY -> R.string.flashcard_easy
        ReviewedRating.UNKNOWN -> null
    }
    Column(Modifier.fillMaxWidth().semantics(mergeDescendants = true) {}, verticalArrangement = Arrangement.spacedBy(2.dp)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            dateText(entry.reviewedAt)?.let { Text(it, style = BodyMedium, color = colors.ink) }
            // The same colour for every rating: forgetting a word is not a mistake.
            if (rating != null) Text(stringResource(rating), style = BodyMedium.copy(fontWeight = FontWeight.Bold), color = colors.ink)
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            entry.predictedPercent?.let { Text(stringResource(R.string.memory_history_guess, it), style = SmallText, color = colors.muted) }
            entry.next?.let { Text(it.asNextReview(), style = SmallText, color = colors.muted) }
        }
    }
}

@Composable
private fun ReviewInterval.asNextReview() =
    if (this == ReviewInterval.Today) stringResource(R.string.memory_history_next_today) else stringResource(R.string.memory_history_next, label())

/** Shapes of the word, the guess, the chart and the schedule. */
@Composable
private fun WordMemorySkeleton() {
    val loading = stringResource(R.string.memory_loading)
    LoadingSkeleton(Modifier.fillMaxWidth().clearAndSetSemantics { contentDescription = loading }, shimmer = true) {
        SkeletonBlock(64.dp, Modifier.fillMaxWidth(0.5f))
        SkeletonBlock(112.dp, Modifier.fillMaxWidth(), radius = PracticeDimens.corner)
        SkeletonBlock(320.dp, Modifier.fillMaxWidth(), radius = PracticeDimens.corner)
        SkeletonBlock(24.dp, Modifier.fillMaxWidth(0.7f))
    }
}

/** The language of the texts, which can differ from the language of the device. */
@Composable
private fun textLocale(): Locale = Locale.forLanguageTag(stringResource(R.string.memory_format_language))

@Composable
private fun dateText(instant: String): String? {
    val pattern = stringResource(R.string.memory_date_pattern)
    val locale = textLocale()
    return remember(instant, pattern, locale) { vietnamDate(instant, pattern, locale) }
}
