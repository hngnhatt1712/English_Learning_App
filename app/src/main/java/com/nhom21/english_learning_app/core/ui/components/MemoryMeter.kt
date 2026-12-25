package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Fill
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.domain.model.MemoryDisplay
import com.nhom21.english_learning_app.domain.model.MemoryStrength
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import com.nhom21.english_learning_app.ui.theme.practiceColors

private const val ValueChangeMillis = 200
private const val TintAlpha = 0.15f
private val ChipShape = RoundedCornerShape(12.dp)
private val MeterText = OwlaType.caption.copy(fontSize = 14.sp, lineHeight = 20.sp, fontWeight = FontWeight.SemiBold)

/**
 * How well one word is remembered. The bar carries the colour and the text always uses the main text colour,
 * because the level colours are too light for small text in dark mode.
 *
 * Read by accessibility services as one sentence, see [spoken].
 */
@Composable
internal fun MemoryMeter(
    display: MemoryDisplay,
    modifier: Modifier = Modifier,
    barSize: DpSize = DpSize(72.dp, 8.dp),
) {
    val colors = practiceColors()
    val description = display.spoken()
    Box(modifier.clearAndSetSemantics { contentDescription = description }) {
        when (display) {
            MemoryDisplay.NotReviewed -> Text(stringResource(R.string.memory_not_reviewed),
                Modifier.border(2.dp, colors.border, ChipShape).padding(horizontal = 10.dp, vertical = 4.dp),
                color = colors.muted, style = MeterText)
            MemoryDisplay.ReviewToday -> TintChip(stringResource(R.string.memory_review_today), OwlaColors.DangerBase)
            is MemoryDisplay.Level -> {
                val name = display.strength.label()
                if (display.percent == null) TintChip(name, display.strength.face)
                else FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp),
                    itemVerticalAlignment = Alignment.CenterVertically) {
                    MemoryBar(display.strength, display.percent, barSize)
                    Text(stringResource(R.string.memory_level_percent, name, display.percent), color = colors.ink, style = MeterText)
                }
            }
        }
    }
}

/** What accessibility services read for this state, in one sentence. */
@Composable
internal fun MemoryDisplay.spoken(): String = when (this) {
    MemoryDisplay.NotReviewed -> stringResource(R.string.memory_not_reviewed)
    MemoryDisplay.ReviewToday -> stringResource(R.string.memory_review_today)
    is MemoryDisplay.Level ->
        if (percent == null) strength.label()
        else stringResource(R.string.memory_level_percent_spoken, strength.label(), percent)
}

@Composable
private fun MemoryStrength.label(): String = stringResource(when (this) {
    MemoryStrength.FADING -> R.string.memory_fading
    MemoryStrength.FAIR -> R.string.memory_fair
    MemoryStrength.STRONG -> R.string.memory_strong
})

private val MemoryStrength.face: Color get() = when (this) {
    MemoryStrength.FADING -> OwlaColors.DangerBase
    MemoryStrength.FAIR -> OwlaColors.SecondaryBase
    MemoryStrength.STRONG -> PracticePalette.SuccessFace
}

@Composable
private fun TintChip(text: String, tone: Color) = Text(text,
    Modifier.background(tone.copy(alpha = TintAlpha), ChipShape).padding(horizontal = 10.dp, vertical = 4.dp),
    color = practiceColors().ink, style = MeterText)

/** At least 3:1 against the surface in both themes. Yellow cannot reach that on white, so there it gets an outline. */
@Composable
private fun MemoryBar(strength: MemoryStrength, percent: Int, size: DpSize) {
    val colors = practiceColors()
    val dark = isOwlaDarkTheme()
    val fill = if (dark) strength.face else when (strength) {
        MemoryStrength.FADING -> OwlaColors.DangerShadow
        MemoryStrength.FAIR -> OwlaColors.SecondaryBase
        MemoryStrength.STRONG -> PracticePalette.SuccessShadow
    }
    val outline = colors.muted.takeIf { !dark && strength == MemoryStrength.FAIR }
    val motion = rememberOwlaSystemMotionEnabled()
    // Starts at the first value, so a row that scrolls into view does not move.
    val fraction by animateFloatAsState(percent / 100f, if (motion) tween(ValueChangeMillis) else snap(), label = "Memory level")
    Box(Modifier.size(size).drawBehind { drawMeter(fraction, fill, outline, colors.border) })
}

/** The gap keeps the filled part readable without relying on its contrast against the rest of the track. */
private fun DrawScope.drawMeter(fraction: Float, fill: Color, outline: Color?, track: Color) {
    fun segment(start: Float, end: Float, color: Color, stroke: Float = 0f) {
        if (end - start <= stroke) return
        val left = if (layoutDirection == LayoutDirection.Rtl) size.width - end else start
        val inset = stroke / 2
        drawRoundRect(color, Offset(left + inset, inset), Size(end - start - stroke, size.height - stroke),
            CornerRadius(size.height / 2), if (stroke > 0f) Stroke(stroke) else Fill)
    }
    val filled = size.width * fraction
    segment(if (filled > 0f) filled + 2.dp.toPx() else 0f, size.width, track)
    segment(0f, filled, fill)
    if (outline != null) segment(0f, filled, outline, stroke = 1.5.dp.toPx())
}
