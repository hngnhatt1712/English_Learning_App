package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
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
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import com.nhom21.english_learning_app.domain.model.retrievabilityPercent
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import com.nhom21.english_learning_app.ui.theme.practiceColors

/** Today's dot, at a height the server sent. [label] is null when another text already says it. */
internal data class ChartToday(val day: Int, val retrievability: Double?, val label: String?)

/** The day of the next review. It is only a line: its height on the curve is never computed. */
internal data class ChartDue(val day: Int, val label: String?)

private const val RevealMillis = 400
private val AxisText = OwlaType.caption.copy(fontSize = 14.sp, lineHeight = 20.sp, fontWeight = FontWeight.Medium)
private val MarkText = AxisText.copy(fontWeight = FontWeight.Bold)

/**
 * How the chance of remembering falls over the days, exactly as the server sent it.
 *
 * Each of [segments] is a separate line, so a simulation can show the jump at every review. Points without a value
 * break the line. A mark outside the days of the curve is left out. Nothing is drawn with fewer than two usable points.
 *
 * Place it on a surface-coloured card. Accessibility services read [description] and nothing else.
 */
@Composable
internal fun ForgettingCurveChart(
    segments: List<List<MemoryCurvePoint>>,
    targetRetention: Double,
    axisTitle: String,
    description: String,
    modifier: Modifier = Modifier,
    today: ChartToday? = null,
    due: ChartDue? = null,
) {
    if (!hasForgettingCurve(segments)) return
    val colors = practiceColors()
    Column(modifier.fillMaxWidth().clearAndSetSemantics { contentDescription = description }, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        BoxWithConstraints(Modifier.fillMaxWidth()) { CurveCanvas(segments, targetRetention, today, due, constraints.maxWidth) }
        FlowRow(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(axisTitle, color = colors.muted, style = AxisText)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Canvas(Modifier.size(24.dp, 2.dp)) { targetLine(colors.muted, 0f, size.width, center.y) }
                Text(stringResource(R.string.memory_chart_target, retrievabilityPercent(targetRetention)), color = colors.muted, style = AxisText)
            }
        }
    }
}

@Composable
private fun CurveCanvas(segments: List<List<MemoryCurvePoint>>, targetRetention: Double, today: ChartToday?, due: ChartDue?, width: Int) {
    val density = LocalDensity.current
    val resources = LocalResources.current
    val measurer = rememberTextMeasurer()
    val (geometry, texts) = remember(segments, targetRetention, today, due, width, density, resources, measurer) {
        val texts = mutableMapOf<String, TextLayoutResult>()
        val marks = setOf(today?.label, due?.label)
        forgettingCurveGeometry(segments, targetRetention, today, due, width.toFloat(), density.chartMetrics(),
            percentLabel = { resources.getString(R.string.memory_percent, it) },
            measure = { text ->
                val layout = texts.getOrPut(text) {
                    measurer.measure(text, if (text in marks) MarkText else AxisText, constraints = Constraints(maxWidth = width))
                }
                TextSize(layout.size.width.toFloat(), layout.size.height.toFloat())
            }) to texts
    }
    if (geometry == null) return

    // Drawn once from left to right. It does not run again after a rotation, a scroll or a reload.
    val motion = rememberOwlaSystemMotionEnabled()
    var revealed by rememberSaveable { mutableStateOf(false) }
    val reveal = remember { Animatable(if (revealed || !motion) 1f else 0f) }
    LaunchedEffect(Unit) {
        revealed = true
        reveal.animateTo(1f, tween(RevealMillis, easing = FastOutSlowInEasing))
    }

    val colors = practiceColors()
    val dark = isOwlaDarkTheme()
    val curve = if (dark) PracticePalette.PrimaryFace else PracticePalette.PrimaryShadow
    val review = if (dark) PracticePalette.AccentFace else PracticePalette.AccentShadow
    Canvas(Modifier.fillMaxWidth().height(with(density) { geometry.height.toDp() })) {
        val plot = geometry.plot
        geometry.percentTicks.forEach { tick ->
            val y = tick.box.top + tick.box.height / 2
            drawLine(colors.border, Offset(plot.left, y), Offset(plot.right, y), 1.dp.toPx())
        }
        targetLine(colors.muted, plot.left, plot.right, geometry.targetY)
        geometry.due?.let { mark ->
            drawLine(review, Offset(mark.x, mark.label?.box?.bottom ?: geometry.today?.label?.box?.bottom ?: plot.top),
                Offset(mark.x, plot.bottom), 2.dp.toPx())
        }
        geometry.today?.let { mark ->
            drawLine(colors.ink, Offset(mark.x, mark.label?.box?.bottom ?: plot.top), Offset(mark.x, geometry.todayDot!!.y), 1.5.dp.toPx(),
                pathEffect = PathEffect.dashPathEffect(floatArrayOf(2.dp.toPx(), 3.dp.toPx())))
        }
        clipRect(right = plot.left + (size.width - plot.left) * reveal.value) {
            geometry.pieces.forEach { piece ->
                if (piece.size == 1) drawCircle(curve, 2.dp.toPx(), piece.single().offset())
                else drawPath(Path().apply {
                    moveTo(piece.first().x, piece.first().y)
                    piece.drop(1).forEach { lineTo(it.x, it.y) }
                }, curve, style = Stroke(3.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
            }
        }
        geometry.todayDot?.let { dot ->
            drawCircle(colors.surface, 8.dp.toPx(), dot.offset())
            drawCircle(colors.ink, 6.dp.toPx(), dot.offset())
        }
        fun label(text: ChartText, muted: Boolean) =
            drawText(texts.getValue(text.text), if (muted) colors.muted else colors.ink, Offset(text.box.left, text.box.top))
        (geometry.percentTicks + geometry.dayTicks).forEach { label(it, muted = true) }
        listOfNotNull(geometry.due?.label, geometry.today?.label).forEach {
            // The line of the label above may pass behind this one.
            drawRect(colors.surface, Offset(it.box.left, it.box.top), Size(it.box.width, it.box.height))
            label(it, muted = false)
        }
    }
}

private fun DrawScope.targetLine(color: Color, left: Float, right: Float, y: Float) = drawLine(color,
    Offset(left, y), Offset(right, y), 2.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(6.dp.toPx(), 4.dp.toPx())))

private fun ChartPoint.offset() = Offset(x, y)

private fun Density.chartMetrics() = ChartMetrics(plotHeight = 180.dp.toPx(), dotRadius = 8.dp.toPx(), axisGap = 8.dp.toPx(), labelGap = 12.dp.toPx())
