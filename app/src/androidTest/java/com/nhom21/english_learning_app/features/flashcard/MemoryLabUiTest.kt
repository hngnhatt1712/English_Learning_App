package com.nhom21.english_learning_app.features.flashcard

import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.DarkMode
import androidx.compose.ui.test.DeviceConfigurationOverride
import androidx.compose.ui.test.FontScale
import androidx.compose.ui.test.ForcedSize
import androidx.compose.ui.test.Locales
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToKey
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.then
import androidx.compose.ui.text.intl.LocaleList
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.FsrsSimulatedReview
import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import com.nhom21.english_learning_app.domain.model.MemorySimulation
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.SimulationSegment
import com.nhom21.english_learning_app.domain.model.Sm2SimulatedReview
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class MemoryLabUiTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    @Test
    fun chartAndTargetAreVisibleTogetherAndSliderAnnouncesOnePercentSteps() {
        var requested = -1
        val state = ready()
        compose.setContent {
            Configured(412, 1f, false, "en-US") {
                MemoryLabScreen(state, emptyActions().copy(retention = { requested = it }))
            }
        }
        compose.onNodeWithText("Forgetting curve").assertIsDisplayed()
        val slider = compose.onNodeWithContentDescription("Memory target")
        slider.assertIsDisplayed()
        slider.performSemanticsAction(SemanticsActions.SetProgress) { set -> set(91f) }
        compose.runOnIdle { assertEquals(91, requested) }
    }

    @Test
    fun chartAndControlsCanBeReachedAcrossFontAndThemeCombinations() {
        val configurations = listOf(320, 412).flatMap { width ->
            listOf(1f, 1.3f, 2f).flatMap { font ->
                listOf(false, true).flatMap { dark ->
                    listOf("en-US", "vi-VN").map { Setup(width, font, dark, it) }
                }
            }
        }
        val setup = mutableStateOf(configurations.first())
        val state = ready()
        compose.setContent {
            val current = setup.value
            key(current) {
                Configured(current.width, current.font, current.dark, current.locale) {
                    MemoryLabScreen(state, emptyActions())
                }
            }
        }
        for (configuration in configurations) {
            compose.runOnIdle { setup.value = configuration }
            val vi = configuration.locale.startsWith("vi")
            compose.onNodeWithText(if (vi) "Phòng thí nghiệm trí nhớ" else "Memory lab").assertIsDisplayed()
            compose.onNode(hasScrollToIndexAction()).performScrollToKey("retention")
            compose.onNodeWithContentDescription(if (vi) "Mục tiêu nhớ" else "Memory target").assertIsDisplayed()
        }
    }

    @Test
    fun customControlsSendTheDayAndRatingWithoutChangingLearning() {
        val state = MemoryLabUiState(scenario = MemoryLabScenario.CUSTOM, pending = false)
        val actions = mutableListOf<FlashcardRating>()
        compose.setContent {
            Configured(320, 1.3f, true, "vi-VN") {
                MemoryLabScreen(state, emptyActions().copy(add = { actions += it }))
            }
        }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("reviews")
        compose.onNodeWithContentDescription("Thêm lượt Tốt, ngày 0").assertIsDisplayed().performClick()
        compose.runOnIdle { assertEquals(listOf(FlashcardRating.GOOD), actions) }
    }

    @Test
    fun outOfRangeShowsItsOwnLabelAndNoDueMarker() {
        val original = ready()
        val result = requireNotNull(original.result)
        val simulation = result.simulation
        val last = simulation.sm2Reviews.last()
        val overflow = simulation.copy(sm2Reviews = simulation.sm2Reviews.dropLast(1) +
            Sm2SimulatedReview.OutOfRange(last.day, last.rating))
        compose.setContent {
            Configured(412, 1f, false, "en-US") {
                MemoryLabScreen(original.copy(result = result.copy(simulation = overflow)), emptyActions())
            }
        }
        compose.onNodeWithText("SM-2 is out of range").assertIsDisplayed()
        compose.onNodeWithText("SM-2 due on day 0").assertDoesNotExist()
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("reviews")
        compose.onNodeWithText("Out of range").assertExists()
    }

    private data class Setup(val width: Int, val font: Float, val dark: Boolean, val locale: String)

    @Composable
    private fun Configured(width: Int, font: Float, dark: Boolean, language: String, content: @Composable () -> Unit) {
        DeviceConfigurationOverride(
            DeviceConfigurationOverride.ForcedSize(DpSize(width.dp, 840.dp)) then
                DeviceConfigurationOverride.FontScale(font) then
                DeviceConfigurationOverride.DarkMode(dark) then
                DeviceConfigurationOverride.Locales(LocaleList(language)),
        ) { English_Learning_AppTheme(darkTheme = dark, content = content) }
    }

    private fun ready(): MemoryLabUiState {
        val state = MemoryLabUiState(pending = false)
        val intervals = listOf(2, 11, 46, 163)
        val fsrs = state.input.reviews.zip(intervals) { review, interval ->
            FsrsSimulatedReview(review.day, ReviewedRating.GOOD, if (review.day == 0) null else 0.91, 1.0, 2.0, interval, review.day + interval)
        }
        val sm2 = state.input.reviews.zip(listOf(1, 6, 15, 38)) { review, interval ->
            Sm2SimulatedReview.Scheduled(review.day, ReviewedRating.GOOD, 2.5, interval, review.day + interval)
        }
        val starts = state.input.reviews.map { it.day }
        val segments = (starts + 385).zipWithNext { start, end ->
            SimulationSegment(start, end, listOf(MemoryCurvePoint(start, 1.0), MemoryCurvePoint(end, 0.85)))
        }
        return state.copy(result = MemoryLabResult(state.input, MemorySimulation(0.9, fsrs, segments, sm2)))
    }

    private fun emptyActions() = MemoryLabActions({}, {}, {}, {}, {}, {}, {}, {})
}
