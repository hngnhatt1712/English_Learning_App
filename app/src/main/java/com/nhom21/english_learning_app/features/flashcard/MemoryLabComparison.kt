package com.nhom21.english_learning_app.features.flashcard

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.ChartDue
import com.nhom21.english_learning_app.core.ui.components.ChartReview
import com.nhom21.english_learning_app.core.ui.components.ForgettingCurveChart
import com.nhom21.english_learning_app.core.ui.components.SimulationChartMarks
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.MemorySimulation
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.Sm2SimulatedReview
import com.nhom21.english_learning_app.domain.model.retrievabilityPercent
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.practiceColors
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.delay

internal data class MemoryLabReviewRow(
    val day: Int,
    val rating: ReviewedRating,
    val forecast: Double?,
    val fsrsInterval: Int,
    val sm2: Sm2SimulatedReview,
)

internal fun MemorySimulation.labRows(): List<MemoryLabReviewRow> =
    fsrsReviews.zip(sm2Reviews).mapIndexed { index, (fsrs, sm2) ->
        MemoryLabReviewRow(
            day = fsrs.day,
            rating = fsrs.rating,
            forecast = fsrs.predictedRetrievability.takeIf { index > 0 && fsrs.day != fsrsReviews[index - 1].day },
            fsrsInterval = fsrs.intervalDays,
            sm2 = sm2,
        )
    }

internal data class MemoryLabDueDays(val fsrs: Int, val sm2: Int?)

internal fun MemorySimulation.labDueDays(): MemoryLabDueDays? = fsrsReviews.lastOrNull()?.let {
    MemoryLabDueDays(it.nextReviewDay, (sm2Reviews.lastOrNull() as? Sm2SimulatedReview.Scheduled)?.nextReviewDay)
}

@Composable
internal fun MemoryLabCurve(result: MemoryLabResult, plotHeight: Dp) {
    val simulation = result.simulation
    val dates = simulation.labDueDays() ?: return
    val colors = practiceColors()
    val segments = remember(simulation) { simulation.fsrsSegments.map { it.points } }
    val lastPoint = segments.lastOrNull()?.lastOrNull() ?: return
    val fsrs = stringResource(R.string.memory_lab_fsrs_due)
    val sm2 = stringResource(R.string.memory_lab_sm2_due)
    val fsrsToday = simulation.fsrsReviews.last().intervalDays == 0
    val fsrsDate = if (fsrsToday) stringResource(R.string.memory_lab_today)
        else scheduledDay(fsrs, dates.fsrs, lastPoint.day)
    val sm2Date = dates.sm2?.let { scheduledDay(sm2, it, lastPoint.day) }
        ?: stringResource(R.string.memory_lab_sm2_out_description)
    val count = result.input.reviews.size
    val lastR = lastPoint.retrievability
    val guess = if (lastR == null) "" else stringResource(
        R.string.memory_lab_chart_end_guess,
        stringResource(R.string.memory_percent, retrievabilityPercent(lastR)),
    )
    val spoken = stringResource(
        R.string.memory_lab_chart_description,
        pluralStringResource(R.plurals.memory_lab_reviews, count, count),
        guess,
        stringResource(R.string.memory_lab_chart_dates, fsrsDate, sm2Date),
    )

    ForgettingCurveChart(
        segments = segments,
        targetRetention = simulation.targetRetention,
        axisTitle = stringResource(R.string.memory_lab_axis),
        description = spoken,
        simulation = SimulationChartMarks(
            reviews = result.input.reviews.map { ChartReview(it.day, it.rating == FlashcardRating.AGAIN) },
            fsrs = ChartDue(dates.fsrs, fsrs),
            sm2 = dates.sm2?.let { ChartDue(it, sm2) },
            combinedLabel = stringResource(R.string.memory_lab_both_due),
        ),
        simulationPlotHeight = plotHeight,
    )
    FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        Text(
            if (fsrsToday) stringResource(R.string.memory_lab_schedule, fsrs, fsrsDate) else fsrsDate,
            style = OwlaType.caption, color = colors.ink,
        )
        Text(sm2Date, style = OwlaType.caption, color = colors.ink)
    }
}

@Composable
private fun scheduledDay(algorithm: String, day: Int, lastDay: Int): String {
    val dayText = stringResource(R.string.memory_lab_due_on_day, algorithm, day)
    return if (day > lastDay) stringResource(R.string.memory_lab_outside, dayText) else dayText
}

@Composable
internal fun MemoryLabComparison(result: MemoryLabResult, modifier: Modifier = Modifier) {
    val simulation = result.simulation
    val rows = remember(simulation) { simulation.labRows() }
    val latest = rows.lastOrNull() ?: return
    val colors = practiceColors()
    val fsrsLabel = stringResource(R.string.memory_lab_fsrs)
    val sm2Label = stringResource(R.string.memory_lab_sm2)
    val summary = when (val sm2 = latest.sm2) {
        is Sm2SimulatedReview.Scheduled -> stringResource(
            R.string.memory_lab_summary, afterInterval(latest.fsrsInterval), afterInterval(sm2.intervalDays),
        )
        is Sm2SimulatedReview.OutOfRange -> stringResource(R.string.memory_lab_summary_out, afterInterval(latest.fsrsInterval))
    }
    var announce by remember(result) { mutableStateOf(false) }
    LaunchedEffect(result) {
        delay(350.milliseconds)
        announce = true
    }
    LabCard {
        LabTitle(R.string.memory_lab_comparison)
        Text(stringResource(R.string.memory_lab_sm2_note), style = OwlaType.caption, color = colors.muted)
        Text(stringResource(R.string.memory_lab_marker_key), style = OwlaType.caption, color = colors.muted)
        Text(
            summary,
            modifier = if (announce) {
                val update = stringResource(R.string.memory_lab_update, summary)
                Modifier.clearAndSetSemantics {
                    liveRegion = LiveRegionMode.Polite
                    contentDescription = update
                }
            } else Modifier,
            style = OwlaType.body,
            color = colors.ink,
        )
        val fontScale = LocalDensity.current.fontScale
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val asTable = maxWidth >= 348.dp && fontScale <= 1.1f
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (asTable) {
                    Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(stringResource(R.string.memory_lab_review_column), Modifier.weight(1.35f), style = OwlaType.caption)
                        Text(fsrsLabel, Modifier.weight(1f), style = OwlaType.caption)
                        Text(sm2Label, Modifier.weight(1f), style = OwlaType.caption)
                    }
                }
                for ((index, row) in rows.withIndex().reversed()) {
                    val isLatest = index == rows.lastIndex
                    LabComparisonRow(
                        row, asTable, isLatest, fsrsLabel, sm2Label,
                        if (isLatest) modifier else Modifier,
                    )
                }
            }
        }
    }
}

@Composable
private fun LabComparisonRow(
    row: MemoryLabReviewRow,
    asTable: Boolean,
    latest: Boolean,
    fsrsLabel: String,
    sm2Label: String,
    modifier: Modifier,
) {
    val colors = practiceColors()
    val fsrsValue = intervalValue(row.fsrsInterval)
    val sm2Value = when (val sm2 = row.sm2) {
        is Sm2SimulatedReview.Scheduled -> intervalValue(sm2.intervalDays)
        is Sm2SimulatedReview.OutOfRange -> stringResource(R.string.memory_lab_out_of_range)
    }
    val day = stringResource(R.string.memory_lab_day, row.day)
    val rating = reviewedRatingLabel(row.rating)
    val title = rating?.let { stringResource(R.string.memory_lab_review_label, day, it) } ?: day
    Column(
        modifier.fillMaxWidth().background(if (latest) colors.background else colors.surface, RoundedCornerShape(12.dp))
            .padding(8.dp),
        verticalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        if (latest) Text(stringResource(R.string.memory_lab_latest), style = OwlaType.caption, color = colors.muted)
        if (asTable) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Column(Modifier.weight(1.35f)) { ReviewText(title, row.forecast) }
                Text(fsrsValue, Modifier.weight(1f), style = OwlaType.body, color = colors.ink)
                Text(sm2Value, Modifier.weight(1f), style = OwlaType.body, color = colors.ink)
            }
        } else {
            ReviewText(title, row.forecast)
            Text(stringResource(R.string.memory_lab_schedule, fsrsLabel, fsrsValue), style = OwlaType.body, color = colors.ink)
            Text(stringResource(R.string.memory_lab_schedule, sm2Label, sm2Value), style = OwlaType.body, color = colors.ink)
            if (!latest) HorizontalDivider(color = colors.border)
        }
    }
}

@Composable
private fun ReviewText(title: String, forecast: Double?) {
    val colors = practiceColors()
    Text(title, style = OwlaType.body, color = colors.ink)
    if (forecast != null) {
        val percent = stringResource(R.string.memory_percent, retrievabilityPercent(forecast))
        Text(stringResource(R.string.memory_lab_guess, percent), style = OwlaType.caption, color = colors.muted)
    }
}

@Composable
private fun intervalValue(days: Int): String =
    if (days == 0) stringResource(R.string.memory_lab_today)
    else pluralStringResource(R.plurals.memory_lab_days, days, days)

@Composable
private fun afterInterval(days: Int): String =
    if (days == 0) stringResource(R.string.flashcard_interval_today)
    else pluralStringResource(R.plurals.memory_lab_after_days, days, days)

@Composable
private fun reviewedRatingLabel(rating: ReviewedRating): String? = when (rating) {
    ReviewedRating.AGAIN -> stringResource(R.string.flashcard_again)
    ReviewedRating.HARD -> stringResource(R.string.flashcard_hard)
    ReviewedRating.GOOD -> stringResource(R.string.flashcard_good)
    ReviewedRating.EASY -> stringResource(R.string.flashcard_easy)
    ReviewedRating.UNKNOWN -> null
}
