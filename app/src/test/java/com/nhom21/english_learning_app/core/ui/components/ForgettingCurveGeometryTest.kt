package com.nhom21.english_learning_app.core.ui.components

import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import kotlin.math.abs
import kotlin.math.pow
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ForgettingCurveGeometryTest {
    @Test
    fun anEmptySimulationOverlayHasTheSameGeometryAsWordMemory() {
        val points = listOf(listOf(MemoryCurvePoint(0, 1.0), MemoryCurvePoint(15, 0.62)))
        val today = ChartToday(2, 0.9, "Today")
        val due = ChartDue(4, "Due")
        fun geometry(overlay: SimulationChartMarks? = null) = forgettingCurveGeometry(
            points, 0.9, today, due, 260f, ChartMetrics(180f, 8f, 8f, 12f),
            { "$it%" }, { TextSize(it.length * 8f, 20f) }, simulation = overlay,
        )
        assertEquals(geometry(), geometry(SimulationChartMarks(emptyList(), ChartDue(16, null), null, "Both")))
    }

    @Test
    fun simulationMarksGroupReviewsAndMergeOrOmitSchedulesByDay() {
        val reviews = listOf(ChartReview(0, false), ChartReview(0, true), ChartReview(14, false))
        fun geometry(fsrs: Int, sm2: Int?) = requireNotNull(forgettingCurveGeometry(
            listOf(listOf(MemoryCurvePoint(0, 1.0), MemoryCurvePoint(20, 0.6))),
            0.9, null, null, 260f, ChartMetrics(180f, 8f, 8f, 12f),
            { "$it%" }, { TextSize(it.length * 8f, 20f) },
            SimulationChartMarks(reviews, ChartDue(fsrs, "FSRS"), sm2?.let { ChartDue(it, "SM-2") }, "Both"),
        ))
        val together = geometry(14, 14)
        assertEquals(ScheduleMark.BOTH, together.schedules.single().kind)
        assertEquals("Both", together.schedules.single().mark.label?.text)
        assertEquals(together.reviews.last().x, together.schedules.single().mark.x, 0.01f)
        assertEquals("2", together.reviews.first().count?.text)
        assertTrue(together.reviews.first().forgotten)
        assertFalse(together.reviews.last().forgotten)
        val close = geometry(14, 15).schedules.mapNotNull { it.mark.label?.box }
        assertFalse(close[0].overlaps(close[1]))
        assertEquals(listOf(ScheduleMark.FSRS), geometry(0, 42).schedules.map { it.kind })
        assertEquals(listOf(ScheduleMark.FSRS), geometry(0, null).schedules.map { it.kind })
        assertTrue(geometry(21, 42).schedules.isEmpty())
    }

    @Test
    fun denseReviewCountsAndTicksDoNotOverlap() {
        val reviews = (0..9).flatMap { listOf(ChartReview(it, false), ChartReview(it, true)) }
        val g = requireNotNull(forgettingCurveGeometry(
            listOf(listOf(MemoryCurvePoint(0, 1.0), MemoryCurvePoint(365, 0.6))),
            0.9, null, null, 260f, ChartMetrics(180f, 8f, 8f, 12f),
            { "$it%" }, { TextSize(it.length * 12f, 30f) },
            SimulationChartMarks(reviews, ChartDue(120, "FSRS"), ChartDue(128, "SM-2"), "Both"),
        ))
        val counts = g.reviews.mapNotNull { it.count?.box }
        assertEquals(10, counts.size)
        counts.forEachIndexed { index, box -> counts.drop(index + 1).forEach { assertFalse(box.overlaps(it)) } }
        assertTrue(counts.all { it.bottom < g.dayTicks.first().box.top })
    }

    // region Vertical axis

    @Test
    fun theAxisStartsAtFiftyOnlyWhenEveryValueIsWellAboveIt() {
        assertEquals(0.5, chartFloor(listOf(1.0, 0.55)), 0.0)
        assertEquals(0.0, chartFloor(listOf(1.0, 0.5499)), 0.0)
        assertEquals(0.0, chartFloor(listOf(1.0, 0.0)), 0.0)
    }

    @Test
    fun theAxisAlwaysNamesBothEnds() {
        assertEquals(listOf(50, 60, 70, 80, 90, 100), percentTicks(0.5, plotHeight = 180f, minimumSpacing = 24f))
        assertEquals(listOf(50, 75, 100), percentTicks(0.5, plotHeight = 180f, minimumSpacing = 48f))
        assertEquals(listOf(50, 100), percentTicks(0.5, plotHeight = 180f, minimumSpacing = 120f))
        assertEquals(listOf(0, 25, 50, 75, 100), percentTicks(0.0, plotHeight = 180f, minimumSpacing = 24f))
        assertEquals(listOf(0, 50, 100), percentTicks(0.0, plotHeight = 180f, minimumSpacing = 48f))
        assertEquals(listOf(0, 100), percentTicks(0.0, plotHeight = 180f, minimumSpacing = 120f))
    }

    // endregion

    // region Horizontal axis

    @Test
    fun dayTicksAreRound() {
        assertEquals(listOf(0, 5, 10), dayTicks(0, 14))
        assertEquals(listOf(0, 5, 10, 15, 20), dayTicks(0, 22))
        assertEquals(listOf(0, 20, 40, 60), dayTicks(0, 67))
        assertEquals(listOf(0, 200, 400, 600), dayTicks(0, 730))
    }

    @Test
    fun everyLengthHasThreeToFiveDistinctTicks() {
        for (last in 2..730) {
            val ticks = dayTicks(0, last)
            assertTrue("$last: $ticks", ticks.size in 3..5 && ticks == ticks.distinct() && ticks.first() == 0 && ticks.last() <= last)
        }
    }

    // endregion

    // region Line

    @Test
    fun aPointWithoutAValueBreaksTheLine() {
        val points = listOf(1.0, null, 0.9, 0.8, null, null, 0.7).mapIndexed(::MemoryCurvePoint)
        assertEquals(listOf(listOf(0), listOf(2, 3), listOf(6)), unbrokenPieces(points).map { piece -> piece.map { it.day } })
        assertEquals(emptyList<Any>(), unbrokenPieces(listOf(MemoryCurvePoint(0, null))))
    }

    @Test
    fun segmentsAreNeverJoined() {
        val geometry = layout(listOf(curve(0..4), curve(4..9)))
        assertEquals(listOf(5, 6), geometry.pieces.map { it.size })
        assertEquals("the jump stays vertical", geometry.pieces[0].last().x, geometry.pieces[1].first().x, 0.01f)
    }

    @Test
    fun aCurveNeedsTwoUsablePointsOnDifferentDays() {
        assertNull(layoutOrNull(emptyList()))
        assertNull(layoutOrNull(listOf(listOf(MemoryCurvePoint(0, 1.0), MemoryCurvePoint(1, null)))))
        assertNull(layoutOrNull(listOf(listOf(MemoryCurvePoint(3, 1.0), MemoryCurvePoint(3, 0.9)))))
        assertNotNull(layoutOrNull(listOf(listOf(MemoryCurvePoint(0, 1.0), MemoryCurvePoint(1, 0.9)))))
    }

    /** The server rounds to four digits. The dot uses its own number, never a point of the curve. */
    @Test
    fun todaysDotIsPlacedByTheNumberOfTheServer() {
        val geometry = layout(listOf(curve(0..22)), ChartToday(5, 0.75, "Today"), ChartDue(11, "Due"))
        val dot = geometry.todayDot!!
        assertEquals(geometry.plot.left + geometry.plot.width * 5 / 22, dot.x, 0.01f)
        assertEquals("halfway between 50% and 100%", geometry.plot.top + geometry.plot.height / 2, dot.y, 0.01f)
        assertEquals(geometry.plot.left + geometry.plot.width * 11 / 22, geometry.due!!.x, 0.01f)
    }

    // endregion

    // region Marks

    @Test
    fun marksOutsideTheCurveAreLeftOut() {
        val geometry = layout(listOf(curve(0..730 step 13)), ChartToday(800, 0.7, "Today"), ChartDue(731, "Due"))
        assertNull(geometry.today)
        assertNull(geometry.todayDot)
        assertNull(geometry.due)
        assertNull("no dot without a height", layout(listOf(curve(0..22)), ChartToday(5, null, "Today")).todayDot)
    }

    @Test
    fun todayOnTheDueDayHasOneLabel() {
        val geometry = layout(listOf(curve(0..22)), ChartToday(11, 0.8998, "Today, due"), ChartDue(11, null))
        assertEquals(geometry.due!!.x, geometry.today!!.x, 0f)
        assertNull(geometry.due.label)
        assertNotNull(geometry.today.label)
    }

    @Test
    fun nearLabelsMoveApartOrStack() {
        val size = TextSize(60f, 20f)
        // Far apart: each centred over its mark.
        placeMarkLabels(300f, 8f, 60f, size, 200f, size).let { (a, b) ->
            assertEquals(30f, a!!.left, 0f); assertEquals(170f, b!!.left, 0f); assertEquals(a.top, b.top, 0f)
        }
        // Near: pushed apart on one row.
        placeMarkLabels(300f, 8f, 140f, size, 160f, size).let { (a, b) ->
            assertFalse(a!!.overlaps(b!!)); assertEquals(a.top, b.top, 0f)
        }
        // Too near, or against an edge: two rows, the first one on top.
        for ((x, y) in listOf(150f to 152f, 10f to 20f, 280f to 295f)) {
            placeMarkLabels(300f, 8f, x, size, y, size).let { (a, b) ->
                assertFalse(a!!.overlaps(b!!)); assertTrue(a.top < b.top)
            }
        }
    }

    /** Every day for both marks, at three widths and three text sizes. */
    @Test
    fun noLabelEverOverlapsOrLeavesTheChart() {
        for (width in listOf(240f, 330f, 900f)) for (scale in listOf(1f, 1.3f, 2f)) for (last in listOf(14, 22, 67, 730)) {
            val step = maxOf(1, last / 22)
            for (todayDay in 0..last step step) for (dueDay in 0..last step step) {
                val case = "width $width, scale $scale, last $last, today $todayDay, due $dueDay"
                val geometry = layout(listOf(curve(0..last step step)), ChartToday(todayDay, value(todayDay), "Today · 100%"),
                    ChartDue(dueDay, "Due".takeIf { todayDay != dueDay }), width, scale)
                val labels = geometry.percentTicks + geometry.dayTicks + listOfNotNull(geometry.today?.label, geometry.due?.label)
                for ((index, label) in labels.withIndex()) {
                    val box = label.box
                    assertTrue("$case: $label", box.left >= -0.01f && box.right <= width + 0.01f && box.top >= -0.01f && box.bottom <= geometry.height + 0.01f)
                    for (other in labels.drop(index + 1)) assertFalse("$case: $label over $other", box.overlaps(other.box))
                }
                for (mark in listOfNotNull(geometry.today, geometry.due)) mark.label?.box?.let {
                    assertTrue("$case: label away from its mark", mark.x >= it.left - 0.01f && mark.x <= it.right + 0.01f)
                }
                val dot = geometry.todayDot!!
                assertTrue(case, labels.none { dot.y - 8 < it.box.bottom && dot.y + 8 > it.box.top && dot.x + 8 > it.box.left && dot.x - 8 < it.box.right })
                assertTrue(case, geometry.dayTicks.size >= 2 && geometry.percentTicks.size >= 2)
            }
        }
    }

    @Test
    fun largerTextMakesTheChartTallerNotTheLineFlatter() {
        val normal = layout(listOf(curve(0..22)), ChartToday(5, 0.94, "Today"), scale = 1f)
        val large = layout(listOf(curve(0..22)), ChartToday(5, 0.94, "Today"), scale = 2f)
        assertEquals(normal.plot.height, large.plot.height, 0f)
        assertTrue(large.height > normal.height)
        assertTrue(large.dayTicks.size <= normal.dayTicks.size)
        assertTrue(abs(large.dayTicks.first().box.height - 2 * normal.dayTicks.first().box.height) < 0.01f)
    }

    // endregion

    /** Any falling line will do here. */
    private fun value(day: Int) = 0.55 + 0.45 * 0.97.pow(day)
    private fun curve(days: IntProgression) = days.map { MemoryCurvePoint(it, value(it)) }

    private fun layout(segments: List<List<MemoryCurvePoint>>, today: ChartToday? = null, due: ChartDue? = null, width: Float = 330f, scale: Float = 1f) =
        requireNotNull(layoutOrNull(segments, today, due, width, scale))

    private fun layoutOrNull(segments: List<List<MemoryCurvePoint>>, today: ChartToday? = null, due: ChartDue? = null, width: Float = 330f, scale: Float = 1f) =
        forgettingCurveGeometry(segments, 0.9, today, due, width, ChartMetrics(plotHeight = 180f, dotRadius = 8f, axisGap = 8f, labelGap = 12f),
            percentLabel = { "$it%" }, measure = { TextSize(minOf(width, it.length * 8f * scale), 20f * scale) })
}
