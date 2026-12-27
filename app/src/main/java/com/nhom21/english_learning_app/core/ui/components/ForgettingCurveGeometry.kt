package com.nhom21.english_learning_app.core.ui.components

import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import kotlin.math.max
import kotlin.math.roundToInt

// Everything the forgetting curve chart computes before drawing. Pure functions in pixels, free of Compose,
// so that the axis, the gaps and the label positions can be tested on the JVM.

/** Below this value the vertical axis has to start at 0% instead of 50%. */
private const val HALF_SCALE_MINIMUM = 0.55
private const val MAX_DAY_TICKS = 5

internal data class ChartBox(val left: Float, val top: Float, val width: Float, val height: Float) {
    val right get() = left + width
    val bottom get() = top + height
    fun overlaps(other: ChartBox) = left < other.right && other.left < right && top < other.bottom && other.top < bottom
}

internal data class ChartText(val text: String, val box: ChartBox)
internal data class TextSize(val width: Float, val height: Float)
internal data class ChartPoint(val x: Float, val y: Float)

/** A vertical mark at [x], with its optional label above the plot. */
internal data class ChartMark(val x: Float, val label: ChartText?)

/** Fixed distances in pixels. */
internal data class ChartMetrics(val plotHeight: Float, val dotRadius: Float, val axisGap: Float, val labelGap: Float)

internal data class ChartReview(val day: Int, val forgotten: Boolean)

internal data class SimulationChartMarks(
    val reviews: List<ChartReview>,
    val fsrs: ChartDue,
    val sm2: ChartDue?,
    val combinedLabel: String,
)

internal enum class ScheduleMark { FSRS, SM2, BOTH }
internal data class PositionedSchedule(val kind: ScheduleMark, val mark: ChartMark)
internal data class PositionedReview(val x: Float, val forgotten: Boolean, val count: ChartText?)

internal data class ChartGeometry(
    val plot: ChartBox,
    val height: Float,
    val percentTicks: List<ChartText>,
    val dayTicks: List<ChartText>,
    /** Unbroken lines. A piece of one point is drawn as a dot. */
    val pieces: List<List<ChartPoint>>,
    val targetY: Float,
    val due: ChartMark?,
    val today: ChartMark?,
    val todayDot: ChartPoint?,
    val schedules: List<PositionedSchedule> = emptyList(),
    val reviews: List<PositionedReview> = emptyList(),
)

/** A line needs two usable points. */
internal fun hasForgettingCurve(segments: List<List<MemoryCurvePoint>>): Boolean =
    segments.sumOf { points -> points.count { it.retrievability != null } } >= 2

/** 0.5 when every value is far enough above it, otherwise 0. */
internal fun chartFloor(values: List<Double>): Double = if (values.all { it >= HALF_SCALE_MINIMUM }) 0.5 else 0.0

/** Splits a segment at every point without a value, so that nothing is drawn across the gap. */
internal fun unbrokenPieces(points: List<MemoryCurvePoint>): List<List<MemoryCurvePoint>> {
    val pieces = mutableListOf<List<MemoryCurvePoint>>()
    var piece = mutableListOf<MemoryCurvePoint>()
    for (point in points) {
        if (point.retrievability != null) piece += point
        else if (piece.isNotEmpty()) { pieces += piece; piece = mutableListOf() }
    }
    if (piece.isNotEmpty()) pieces += piece
    return pieces
}

/** Multiples of 1, 2 or 5 times a power of ten: at most [maxCount] and, from day 2 on, at least three. */
internal fun dayTicks(first: Int, last: Int, maxCount: Int = MAX_DAY_TICKS): List<Int> {
    var power = 1
    while (true) {
        for (base in intArrayOf(1, 2, 5)) {
            val step = base * power
            val start = (first + step - 1).floorDiv(step) * step
            val ticks = (start..last step step).toList()
            if (ticks.size <= maxCount) return ticks
        }
        power *= 10
    }
}

/** Whole percentages from [floor] to 100, with steps wide enough for labels that need [minimumSpacing] pixels each. */
internal fun percentTicks(floor: Double, plotHeight: Float, minimumSpacing: Float): List<Int> {
    val bottom = (floor * 100).roundToInt()
    val steps = if (bottom == 0) intArrayOf(25, 50, 100) else intArrayOf(10, 25, 50)
    val step = steps.firstOrNull { plotHeight * it / (100 - bottom) >= minimumSpacing } ?: steps.last()
    return (bottom..100 step step).toList()
}

/**
 * Places the labels of two marks in the band above the plot. They share one row when both fit next to each other,
 * otherwise [first] goes above [second]. Every label stays inside [width] and over its own mark.
 */
internal fun placeMarkLabels(width: Float, gap: Float, firstX: Float, first: TextSize?, secondX: Float, second: TextSize?): Pair<ChartBox?, ChartBox?> {
    fun centred(x: Float, size: TextSize, top: Float) =
        ChartBox((x - size.width / 2).coerceIn(0f, max(0f, width - size.width)), top, size.width, size.height)
    if (first == null || second == null) return first?.let { centred(firstX, it, 0f) } to second?.let { centred(secondX, it, 0f) }

    val swapped = firstX > secondX
    var left = if (swapped) centred(secondX, second, 0f) else centred(firstX, first, 0f)
    var right = if (swapped) centred(firstX, first, 0f) else centred(secondX, second, 0f)
    val (leftX, rightX) = if (swapped) secondX to firstX else firstX to secondX
    if (left.right + gap > right.left && rightX - leftX >= gap) {
        // Push both away from the middle, each still touching its own mark.
        val middle = (leftX + rightX) / 2
        left = left.copy(left = minOf(left.left, middle - gap / 2 - left.width))
        right = right.copy(left = maxOf(right.left, middle + gap / 2))
    }
    val oneRow = left.right + gap <= right.left + 0.01f && left.left >= 0f && right.right <= width
    if (!oneRow) return centred(firstX, first, 0f) to centred(secondX, second, first.height + gap / 2)
    val height = max(left.height, right.height)
    left = left.copy(top = height - left.height)
    right = right.copy(top = height - right.height)
    return if (swapped) right to left else left to right
}

/**
 * Lays out the whole chart for [width]. The plot keeps its height and the chart grows with the text size instead.
 * [measure] returns the size of a text wrapped at the width of the chart.
 */
internal fun forgettingCurveGeometry(
    segments: List<List<MemoryCurvePoint>>,
    targetRetention: Double,
    today: ChartToday?,
    due: ChartDue?,
    width: Float,
    metrics: ChartMetrics,
    percentLabel: (Int) -> String,
    measure: (String) -> TextSize,
    simulation: SimulationChartMarks? = null,
): ChartGeometry? {
    if (!hasForgettingCurve(segments)) return null
    val points = segments.flatten()
    val first = points.minOf { it.day }
    val last = points.maxOf { it.day }
    if (last <= first) return null
    val visibleToday = today?.takeIf { it.day in first..last && it.retrievability != null }
    val visibleDue = due?.takeIf { it.day in first..last }
    val floor = chartFloor(points.mapNotNull { it.retrievability } + targetRetention + listOfNotNull(visibleToday?.retrievability))

    val percentSize = measure(percentLabel(100))
    val percents = percentTicks(floor, metrics.plotHeight, percentSize.height * 1.2f)
    val percentSizes = percents.map { measure(percentLabel(it)) }
    val plotLeft = percentSizes.maxOf { it.width } + metrics.axisGap
    val plotWidth = max(1f, width - metrics.dotRadius - plotLeft)
    fun x(day: Int) = plotLeft + plotWidth * (day - first) / (last - first)

    val (dueBox, todayBox) = placeMarkLabels(width, metrics.labelGap,
        visibleDue?.let { x(it.day) } ?: 0f, visibleDue?.label?.let(measure),
        visibleToday?.let { x(it.day) } ?: 0f, visibleToday?.label?.let(measure))
    val schedules = simulation?.let { positionSchedules(it, first..last, width, metrics.labelGap, ::x, measure) }
        .orEmpty()
    val band = maxOf(dueBox?.bottom ?: 0f, todayBox?.bottom ?: 0f, schedules.maxOfOrNull { it.mark.label?.box?.bottom ?: 0f } ?: 0f)
    val plot = ChartBox(plotLeft, band + max(percentSize.height / 2, metrics.dotRadius) + metrics.labelGap / 2, plotWidth, metrics.plotHeight)
    fun y(value: Double) = plot.bottom - (plot.height * (value - floor) / (1 - floor)).toFloat()

    val reviews = simulation?.let {
        positionReviews(it.reviews, first..last, plot, width, metrics, ::x, measure)
    }.orEmpty()
    val dayTop = if (reviews.isEmpty()) plot.bottom + metrics.axisGap
        else maxOf(plot.bottom + metrics.dotRadius, reviews.maxOfOrNull { it.count?.box?.bottom ?: 0f } ?: 0f) + metrics.axisGap
    val dayLabels = dayLabels(first, last) { day ->
        val size = measure(day.toString())
        val minimum = plotLeft - metrics.axisGap / 2
        ChartText(day.toString(), ChartBox((x(day) - size.width / 2).coerceIn(minimum, max(minimum, width - size.width)), dayTop, size.width, size.height))
    }
    return ChartGeometry(
        plot = plot,
        height = dayLabels.maxOf { it.box.bottom },
        percentTicks = percents.zip(percentSizes) { percent, size ->
            ChartText(percentLabel(percent), ChartBox(plotLeft - metrics.axisGap - size.width, y(percent / 100.0) - size.height / 2, size.width, size.height))
        },
        dayTicks = dayLabels,
        pieces = segments.flatMap(::unbrokenPieces).map { piece -> piece.map { ChartPoint(x(it.day), y(it.retrievability!!)) } },
        targetY = y(targetRetention),
        due = visibleDue?.let { mark -> ChartMark(x(mark.day), dueBox?.let { ChartText(mark.label!!, it) }) },
        today = visibleToday?.let { mark -> ChartMark(x(mark.day), todayBox?.let { ChartText(mark.label!!, it) }) },
        todayDot = visibleToday?.let { ChartPoint(x(it.day), y(it.retrievability!!)) },
        schedules = schedules,
        reviews = reviews,
    )
}

private fun positionSchedules(
    simulation: SimulationChartMarks,
    days: IntRange,
    width: Float,
    gap: Float,
    x: (Int) -> Float,
    measure: (String) -> TextSize,
): List<PositionedSchedule> {
    val fsrs = simulation.fsrs.takeIf { it.day in days }
    val sm2 = simulation.sm2?.takeIf { it.day in days }
    val entries = if (fsrs != null && sm2?.day == fsrs.day) listOf(ScheduleMark.BOTH to ChartDue(fsrs.day, simulation.combinedLabel))
        else listOfNotNull(fsrs?.let { ScheduleMark.FSRS to it }, sm2?.let { ScheduleMark.SM2 to it })
    val first = entries.getOrNull(0)?.second
    val second = entries.getOrNull(1)?.second
    val (firstBox, secondBox) = placeMarkLabels(
        width, gap, first?.let { x(it.day) } ?: 0f, first?.label?.let(measure),
        second?.let { x(it.day) } ?: 0f, second?.label?.let(measure),
    )
    return entries.mapIndexed { index, (kind, due) ->
        val box = if (index == 0) firstBox else secondBox
        PositionedSchedule(kind, ChartMark(x(due.day), box?.let { ChartText(requireNotNull(due.label), it) }))
    }
}

private fun positionReviews(
    reviews: List<ChartReview>,
    days: IntRange,
    plot: ChartBox,
    width: Float,
    metrics: ChartMetrics,
    x: (Int) -> Float,
    measure: (String) -> TextSize,
): List<PositionedReview> {
    val laneEnds = mutableListOf<Float>()
    val countHeight = measure("20").height + metrics.axisGap / 2
    return reviews.filter { it.day in days }.groupBy { it.day }.toSortedMap().map { (day, group) ->
        val markerX = x(day)
        val count = if (group.size == 1) null else {
            val text = group.size.toString()
            val size = measure(text)
            val left = (markerX - size.width / 2).coerceIn(0f, maxOf(0f, width - size.width))
            val lane = laneEnds.indexOfFirst { it + metrics.axisGap / 2 <= left }.let {
                if (it < 0) laneEnds.size else it
            }
            if (lane == laneEnds.size) laneEnds.add(left + size.width) else laneEnds[lane] = left + size.width
            ChartText(text, ChartBox(left, plot.bottom + metrics.dotRadius + lane * countHeight, size.width, size.height))
        }
        PositionedReview(markerX, group.any { it.forgotten }, count)
    }
}

/** Fewer labels when they are wide, never smaller ones. */
private fun dayLabels(first: Int, last: Int, place: (Int) -> ChartText): List<ChartText> {
    for (count in MAX_DAY_TICKS downTo 3) {
        val labels = dayTicks(first, last, count).map(place)
        val spaced = labels.zipWithNext().all { (a, b) -> a.box.right + a.box.height / 4 <= b.box.left }
        if (labels.isNotEmpty() && spaced) return labels
    }
    return listOf(place(first), place(last))
}
