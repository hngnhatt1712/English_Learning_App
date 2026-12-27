package com.nhom21.english_learning_app.features.flashcard

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.IntervalPreview
import com.nhom21.english_learning_app.domain.model.ReviewInterval
import com.nhom21.english_learning_app.domain.model.daysFor
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticePalette

private class RatingOption(val rating: FlashcardRating, @param:StringRes val label: Int, val face: Color, val base: Color)

/** Order and colours are fixed by the design system. */
private val RatingOptions = listOf(
    RatingOption(FlashcardRating.AGAIN, R.string.flashcard_again, OwlaColors.DangerBase, OwlaColors.DangerShadow),
    RatingOption(FlashcardRating.HARD, R.string.flashcard_hard, PracticePalette.AccentFace, PracticePalette.AccentShadow),
    RatingOption(FlashcardRating.GOOD, R.string.flashcard_good, PracticePalette.PrimaryFace, PracticePalette.PrimaryShadow),
    RatingOption(FlashcardRating.EASY, R.string.flashcard_easy, PracticePalette.SuccessFace, PracticePalette.SuccessShadow),
)

/** The longest text of every bucket: buttons are sized for these, not for the card on screen. */
private val WidestIntervals = listOf(
    ReviewInterval.Today, ReviewInterval.Days(29), ReviewInterval.Months(12), ReviewInterval.Years(99),
)

private val LabelStyle = OwlaType.button.copy(fontSize = 18.sp, lineHeight = 24.sp)
private val IntervalStyle = OwlaType.caption.copy(fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
private val Gap = 12.dp
private val TextGap = 2.dp
private val ChipHorizontal = 8.dp
private val ChipVertical = 1.dp

/** Horizontal padding [Owla3DButton] puts around its content. */
private val ButtonContentPadding = 6.dp

/**
 * [preview] is what the server will do for each rating; nothing is estimated here. All four buttons
 * keep one size, with or without a preview, so the layout does not move between cards.
 */
@Composable
internal fun FlashcardRatingButtons(
    preview: IntervalPreview?,
    enabled: Boolean,
    onRate: (FlashcardRating) -> Unit,
) {
    val labels = RatingOptions.map { stringResource(it.label) }
    val intervals = RatingOptions.map { option -> ReviewInterval.of(preview?.daysFor(option.rating)) }
    val reserved = WidestIntervals.map { it.label() }
    val shown = intervals.mapNotNull { it?.label() }
    val measurer = rememberTextMeasurer()
    val density = LocalDensity.current
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        fun width(texts: List<String>, style: TextStyle) =
            with(density) { texts.maxOf { measurer.measure(it, style).size.width }.toDp() }
        val widest = maxOf(width(labels, LabelStyle), width(reserved, IntervalStyle) + ChipHorizontal * 2) + 32.dp
        val columns = if (maxWidth >= widest.coerceAtLeast(96.dp) * 4 + Gap * 3) 4 else 2
        val content = (maxWidth - Gap * (columns - 1)) / columns - ButtonContentPadding * 2
        fun height(texts: List<String>, style: TextStyle, available: Dp) = with(density) {
            val limit = Constraints(maxWidth = available.roundToPx().coerceAtLeast(1))
            texts.maxOf { measurer.measure(it, style, constraints = limit).size.height }.toDp()
        }
        val height = height(labels, LabelStyle, content) + TextGap +
            height(reserved + shown, IntervalStyle, content - ChipHorizontal * 2) + ChipVertical * 2 + 16.dp
        Column(verticalArrangement = Arrangement.spacedBy(Gap)) {
            RatingOptions.indices.chunked(columns).forEach { row ->
                Row(horizontalArrangement = Arrangement.spacedBy(Gap)) {
                    row.forEach { index ->
                        val option = RatingOptions[index]
                        val interval = intervals[index]
                        Owla3DButton(
                            text = labels[index],
                            onClick = { onRate(option.rating) },
                            modifier = Modifier.weight(1f),
                            baseColor = option.face,
                            shadowColor = option.base,
                            textColor = OwlaColors.LightSurface,
                            enabled = enabled,
                            height = height.coerceAtLeast(56.dp),
                            labelStyle = LabelStyle,
                            contentDescription = interval?.spokenWith(labels[index]),
                            supporting = interval?.let { { IntervalChip(it.label(), option.base, enabled) } },
                        )
                    }
                }
            }
        }
    }
}

@Composable
internal fun MemoryLabRatingButtons(day: Int, enabled: Boolean, onAdd: (FlashcardRating) -> Unit) {
    val fontScale = LocalDensity.current.fontScale
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val columns = if (maxWidth >= 288.dp * fontScale) 4 else 2
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            for (row in RatingOptions.chunked(columns)) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    for (option in row) {
                        val label = stringResource(option.label)
                        Owla3DButton(
                            text = label,
                            onClick = { onAdd(option.rating) },
                            modifier = Modifier.weight(1f),
                            baseColor = option.face,
                            shadowColor = option.base,
                            textColor = OwlaColors.LightSurface,
                            height = (24.dp * fontScale + 22.dp).coerceAtLeast(48.dp),
                            labelStyle = LabelStyle,
                            enabled = enabled,
                            contentDescription = stringResource(R.string.memory_lab_add_spoken, label, day),
                        )
                    }
                }
            }
        }
    }
}

/** White on the button face is only 3:1, too low for small text. On the button's own darker tone it is at least 4.7:1. */
@Composable
private fun IntervalChip(text: String, tone: Color, enabled: Boolean) {
    Text(
        text,
        Modifier.padding(top = TextGap)
            .background(if (enabled) tone else tone.copy(alpha = 0.35f), RoundedCornerShape(12.dp))
            .padding(horizontal = ChipHorizontal, vertical = ChipVertical),
        color = OwlaColors.LightSurface,
        style = IntervalStyle,
        textAlign = TextAlign.Center,
    )
}
