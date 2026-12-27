package com.nhom21.english_learning_app.features.flashcard

import android.app.UiAutomation
import android.graphics.Bitmap
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.DarkMode
import androidx.compose.ui.test.DeviceConfigurationOverride
import androidx.compose.ui.test.FontScale
import androidx.compose.ui.test.ForcedSize
import androidx.compose.ui.test.Locales
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertHasNoClickAction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToKey
import androidx.compose.ui.test.then
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.intl.LocaleList
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.test.platform.app.InstrumentationRegistry
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.MemoryMeter
import com.nhom21.english_learning_app.domain.model.FlashcardWord
import com.nhom21.english_learning_app.domain.model.MemoryDisplay
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemoryStrength
import com.nhom21.english_learning_app.domain.model.VocabularyStatus
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.practiceColors
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class FlashcardLibraryUiTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    private data class Setup(val width: Int, val font: Float, val dark: Boolean, val language: String) {
        val name get() = "$width-font${(font * 100).toInt()}-${if (dark) "dark" else "light"}-$language"
    }

    private val setups = listOf(320, 412).flatMap { width -> listOf(1f, 1.3f, 2f).flatMap { font ->
        listOf(false, true).flatMap { dark -> listOf("en", "vi").map { Setup(width, font, dark, it) } }
    } }

    @Composable
    private fun Configured(setup: Setup, height: Int = 800, content: @Composable () -> Unit) = DeviceConfigurationOverride(
        DeviceConfigurationOverride.ForcedSize(DpSize(setup.width.dp, height.dp)) then
            DeviceConfigurationOverride.FontScale(setup.font) then
            DeviceConfigurationOverride.DarkMode(setup.dark) then
            DeviceConfigurationOverride.Locales(LocaleList(setup.language)),
    ) { English_Learning_AppTheme(darkTheme = setup.dark, content = content) }

    // region MemoryMeter

    @Test
    fun meterShowsEveryRuleInEverySetup() {
        var setup by mutableStateOf(setups.first())
        compose.setContent {
            Configured(setup) {
                key(setup) {
                    Column(Modifier.fillMaxWidth().background(practiceColors().surface).padding(16.dp).testTag("root"),
                        verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Meters.forEach { MemoryMeter(it.display) }
                    }
                }
            }
        }
        for (current in setups) {
            compose.runOnIdle { setup = current }
            val vietnamese = current.language == "vi"
            Meters.forEach { meter ->
                compose.onNodeWithContentDescription(if (vietnamese) meter.spokenVi else meter.spokenEn).assertIsDisplayed()
                compose.onNodeWithText(if (vietnamese) meter.textVi else meter.textEn, useUnmergedTree = true).assertIsDisplayed()
            }
            compose.onAllNodesWithText("%", substring = true, useUnmergedTree = true).assertCountEquals(3)
            assertNoClippedText("meter ${current.name}")
            save("meter-${current.name}", compose.onNodeWithTag("root").captureToImage().asAndroidBitmap())
        }
    }

    /** The bar must match the number next to it, and starts there without moving. */
    @Test
    fun barLengthMatchesThePercentageFromTheFirstFrame() {
        compose.mainClock.autoAdvance = false
        val percents = listOf(0, 25, 50, 75, 100)
        compose.setContent {
            Configured(Setup(412, 1f, false, "en")) {
                Column(Modifier.background(practiceColors().surface)) {
                    percents.forEach { MemoryMeter(MemoryDisplay.Level(MemoryStrength.STRONG, it), Modifier.testTag("$it"), DpSize(200.dp, 20.dp)) }
                }
            }
        }
        val density = compose.onNodeWithTag("0").fetchSemanticsNode().layoutInfo.density.density
        for (percent in percents) {
            val image = compose.onNodeWithTag("$percent").captureToImage().asAndroidBitmap().copy(Bitmap.Config.ARGB_8888, false)
            val fill = PracticePalette.SuccessShadow.toArgb()
            val filled = (0 until (200 * density).toInt()).count { image.getPixel(it, image.height / 2) == fill } / density
            assertEquals("$percent%", percent * 2f, filled, 2f)
        }
    }

    @Test
    fun fsrsSampleBarsMatchTheirTokensAndWidthsInBothThemes() {
        val samples = listOf(
            MemoryDisplay.Level(MemoryStrength.STRONG, 100),
            MemoryDisplay.Level(MemoryStrength.STRONG, 94),
            MemoryDisplay.Level(MemoryStrength.FAIR, 89),
            MemoryDisplay.Level(MemoryStrength.FAIR, 86),
            MemoryDisplay.Level(MemoryStrength.FADING, 65),
        )
        var dark by mutableStateOf(false)
        compose.setContent {
            Configured(Setup(412, 1f, dark, "vi")) {
                Column(Modifier.background(practiceColors().surface).padding(12.dp).testTag("samples"),
                    verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    samples.forEach { display ->
                        MemoryMeter(display, Modifier.testTag("sample-${display.percent}"), DpSize(200.dp, 20.dp))
                    }
                    MemoryMeter(MemoryDisplay.ReviewToday)
                    MemoryMeter(MemoryDisplay.NotReviewed)
                }
            }
        }
        for (isDark in listOf(false, true)) {
            compose.runOnIdle { dark = isDark }
            val strong = if (isDark) PracticePalette.SuccessFace else PracticePalette.SuccessShadow
            val fading = if (isDark) OwlaColors.DangerBase else OwlaColors.DangerShadow
            val colors = listOf(strong, strong, OwlaColors.SecondaryBase, OwlaColors.SecondaryBase, fading)
            samples.zip(colors).forEach { (display, token) ->
                val percent = requireNotNull(display.percent)
                val node = compose.onNodeWithTag("sample-$percent").assertIsDisplayed()
                val density = node.fetchSemanticsNode().layoutInfo.density.density
                val bitmap = node.captureToImage().asAndroidBitmap().copy(Bitmap.Config.ARGB_8888, false)
                val barWidth = (200 * density).toInt()
                val y = (10 * density).toInt()
                val center = barWidth / 3
                assertEquals("dark=$isDark percent=$percent", token.toArgb(), bitmap.getPixel(center, y))
                // Measure the whole painted segment, including the light-theme outline and edge antialiasing.
                val background = bitmap.getPixel(barWidth + 1, y)
                val start = (center downTo 0).firstOrNull { bitmap.getPixel(it, y) == background }?.plus(1) ?: 0
                val end = (center until barWidth).firstOrNull { bitmap.getPixel(it, y) == background } ?: barWidth
                assertEquals("dark=$isDark percent=$percent", percent.toFloat(), 100f * (end - start) / barWidth, 1f)
            }
            compose.onNodeWithContentDescription("Cần ôn lại hôm nay").assertIsDisplayed()
            compose.onNodeWithContentDescription("Chưa ôn").assertIsDisplayed()
            save("and06-memory-${if (isDark) "dark" else "light"}",
                compose.onNodeWithTag("samples").captureToImage().asAndroidBitmap())
        }
    }

    // endregion

    // region Library rows

    @Test
    fun rowsAreCompleteInEverySetup() {
        var setup by mutableStateOf(setups.first())
        compose.setContent { Configured(setup, 2000) { key(setup) { Box(Modifier.testTag("root")) { Library(state(Words)) } } } }
        for (current in setups) {
            compose.runOnIdle { setup = current }
            val vietnamese = current.language == "vi"
            val root = compose.onNodeWithTag("root").bounds()
            val density = compose.onNodeWithTag("root").fetchSemanticsNode().layoutInfo.density.density
            Words.zip(if (vietnamese) RowsVi else RowsEn).forEach { (word, spoken) ->
                compose.onNode(hasScrollToIndexAction()).performScrollToKey("word-${word.id}")
                val row = compose.onNodeWithContentDescription(spoken).assertHasNoClickAction().bounds()
                val speaker = compose.onNodeWithContentDescription(speaker(word, vietnamese)).assertHasClickAction().bounds()
                val label = "${current.name} ${word.word}"
                assertTrue("$label: speaker size", speaker.width / density >= 47.9f && speaker.height / density >= 47.9f)
                assertTrue("$label: speaker inside the screen", speaker.left >= root.left && speaker.right <= root.right)
                assertTrue("$label: text beside the speaker", row.left >= speaker.right && row.right <= root.right)
                assertNoClippedText(label)
            }
            compose.onNode(hasScrollToIndexAction()).performScrollToKey("header")
            save("library-${current.name}", compose.onNodeWithTag("root").captureToImage().asAndroidBitmap())
        }
    }

    /** SM-2 and old backends: no meter, no gap, and the same row height as before the meter existed. */
    @Test
    fun rowsWithoutALevelLookLikeBefore() {
        val plain = Words.map { it.copy(memoryLevel = null, retrievability = null) }
        compose.setContent {
            Configured(Setup(412, 1f, false, "vi"), 2000) {
                Column {
                    // The text column of a row as it was before AND-03.
                    Column(Modifier.testTag("before")) {
                        Text("baby", style = OwlaType.h2.copy(fontSize = 20.sp))
                        Text("em bé", style = OwlaType.body.copy(fontWeight = FontWeight.Medium))
                    }
                    Library(state(plain))
                }
            }
        }
        compose.onAllNodesWithText("%", substring = true, useUnmergedTree = true).assertCountEquals(0)
        assertEquals(compose.onNodeWithTag("before").bounds().height, compose.onNodeWithContentDescription("baby, em bé").bounds().height, 0.5f)
    }

    @Test
    fun aRowBecomesAButtonOnlyWithAnAction() {
        var clicked: FlashcardWord? = null
        compose.setContent { Configured(Setup(412, 1f, false, "vi"), 2000) { Library(state(Words)) { clicked = it } } }
        val row = compose.onNodeWithContentDescription(RowsVi.first()).assertHasClickAction()
        assertEquals(Role.Button, row.fetchSemanticsNode().config.getOrNull(SemanticsProperties.Role))
        row.performClick()
        compose.runOnIdle { assertEquals(Words.first(), clicked) }
    }

    /** The tree Android hands to TalkBack. */
    @Test
    fun talkBackStopsOncePerWordAndOncePerSpeaker() {
        compose.setContent { Configured(Setup(412, 1f, false, "vi"), 2000) { Library(state(Words)) } }
        val nodes = accessibilityNodes(RowsVi.first())
        val texts = nodes.flatMap { listOfNotNull(it.contentDescription?.toString(), it.text?.toString()) }
        for ((word, spoken) in Words.zip(RowsVi)) {
            assertEquals("$spoken in $texts", 1, texts.count { it == spoken })
            assertEquals(1, texts.count { it == speaker(word, true) })
            assertTrue("${word.word} must not be a separate stop", word.word !in texts && word.meaning !in texts)
            val row = nodes.single { it.contentDescription?.toString() == spoken }
            assertTrue("$spoken is not a button", !row.isClickable && row.className != "android.widget.Button")
        }
        assertTrue("$texts", texts.none { "·" in it })
        assertTrue("no progress bar", nodes.none { it.rangeInfo != null })
    }

    // endregion

    // region Screen

    @Test
    fun reloadKeepsTheScrollPosition() {
        val words = List(60) { word("w%02d".format(it), "nghĩa $it", MemoryLevel.FAIR, 2, 0.8) }
        var state by mutableStateOf(state(words))
        compose.setContent { Configured(Setup(412, 1f, false, "vi")) { Library(state) } }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("word-w30")
        fun top(percent: String) = compose.onNodeWithContentDescription("w31, nghĩa 31, $percent").assertIsDisplayed().bounds().top
        val before = top("Tạm nhớ, 80 phần trăm")

        compose.runOnIdle { state = state.copy(refreshing = true, topicsLoading = true) }
        assertEquals(before, top("Tạm nhớ, 80 phần trăm"))
        compose.runOnIdle {
            state = state(words.map { it.copy(memoryLevel = MemoryLevel.STRONG, retrievability = 1.0) })
        }
        assertEquals(before, top("Nhớ chắc, 100 phần trăm"))
    }

    @Test
    fun failedReloadKeepsTheWordsAndOffersARetry() {
        var state by mutableStateOf(state(Words))
        var retries = 0
        compose.setContent { Configured(Setup(412, 1f, false, "vi"), 2000) { Library(state, onRetry = { retries++ }) } }
        compose.runOnIdle { state = state.copy(refreshError = ApiErrorType.NETWORK) }
        compose.onNodeWithText("Chưa cập nhật được kho từ. Danh sách đang xem vẫn còn đây.").assertIsDisplayed()
        compose.onNodeWithContentDescription(RowsVi.first()).assertIsDisplayed()
        compose.onNodeWithText("Thử lại").performClick()
        compose.runOnIdle { assertEquals(1, retries) }
    }

    /** Everything but server data follows the device language. ErrorState is shared and always Vietnamese, so it is left out. */
    @Test
    fun noStateMixesLanguages() {
        val cases = mapOf(
            "words" to state(Words).copy(hasMore = true),
            "one-word" to state(Words.take(1)),
            "appending" to state(Words).copy(appending = true, hasMore = true),
            "append-error" to state(Words).copy(hasMore = true, appendError = ApiErrorType.NETWORK),
            "refreshing" to state(Words).copy(refreshing = true),
            "refresh-error" to state(Words).copy(refreshError = ApiErrorType.NETWORK),
            "topics-loading" to state(Words).copy(topics = emptyList(), topicsLoading = true),
            "topics-error" to state(Words).copy(topics = emptyList(), topicsError = true),
            "empty" to state(emptyList()).copy(topics = emptyList()),
            "no-results" to state(emptyList()).copy(query = "xyz"),
        )
        val data = Words.flatMap { listOf(it.word, it.meaning, it.topicName) } + "xyz"
        compose.mainClock.autoAdvance = false
        var setup by mutableStateOf(setups.first())
        var case by mutableStateOf("words")
        var due by mutableStateOf<Int?>(3)
        compose.setContent {
            Configured(setup, 2000) { key(setup, case) { Box(Modifier.testTag("root")) { Library(cases.getValue(case), due = due) } } }
        }
        for (current in setups.filter { it.width == 320 && !it.dark || it.font == 1f }) {
            cases.keys.forEachIndexed { index, name ->
                compose.runOnUiThread { setup = current; case = name; due = listOf(null, 0, 1, 3)[index % 4] }
                compose.mainClock.advanceTimeBy(600)
                val texts = compose.onAllNodes(hasTextLayout(), useUnmergedTree = true).fetchSemanticsNodes()
                    .flatMap { it.config[SemanticsProperties.Text] }.map { it.text }.filter { it !in data && it.any(Char::isLetter) }
                assertTrue("$name: $texts", texts.size >= 5)
                texts.forEach { text ->
                    val hasVietnamese = text.any { it in 'À'..'ỹ' }
                    assertEquals("${current.name} $name shows \"$text\"", current.language == "vi", hasVietnamese)
                }
                assertNoClippedText("${current.name} $name")
                save("state-$name-${current.name}", compose.onNodeWithTag("root").captureToImage().asAndroidBitmap())
            }
        }
    }

    // endregion

    @Composable
    private fun Library(state: FlashcardLibraryUiState, due: Int? = 3, onRetry: () -> Unit = {}, onWordClick: ((FlashcardWord) -> Unit)? = null) =
        FlashcardLibraryScreen(state, due, dueLoading = false, onBack = {}, onReview = {}, onLesson = {}, onSearch = {}, onTopic = {},
            onMore = {}, onRetry = onRetry, onClear = {}, onTopicsRetry = {}, onWordClick = onWordClick)

    private fun state(words: List<FlashcardWord>) = FlashcardLibraryUiState(words = words, total = words.size, loading = false,
        page = 1, totalPages = 1, topics = listOf(FlashcardTopic("topic", "Family")))

    private fun accessibilityNodes(expected: String): List<AccessibilityNodeInfo> {
        val automation = InstrumentationRegistry.getInstrumentation().getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)
        compose.waitForIdle()
        fun AccessibilityNodeInfo.collect(): List<AccessibilityNodeInfo> =
            listOf(this) + (0 until childCount).flatMap { getChild(it)?.collect().orEmpty() }
        val deadline = SystemClock.uptimeMillis() + 20_000
        while (SystemClock.uptimeMillis() < deadline) {
            val nodes = automation.rootInActiveWindow?.collect().orEmpty()
            if (nodes.any { it.contentDescription?.toString() == expected }) return nodes
            SystemClock.sleep(200)
        }
        error("$expected was never exposed")
    }

    private fun hasTextLayout() = SemanticsMatcher("has text") {
        it.config.getOrNull(SemanticsActions.GetTextLayoutResult) != null && it.config.getOrNull(SemanticsProperties.Text) != null
    }

    private fun SemanticsNodeInteraction.bounds(): Rect = fetchSemanticsNode().boundsInRoot

    private fun assertNoClippedText(label: String) {
        val nodes = compose.onAllNodes(hasTextLayout(), useUnmergedTree = true).fetchSemanticsNodes()
        assertTrue("$label has text", nodes.isNotEmpty())
        compose.runOnUiThread { nodes.forEach { node ->
            val layouts = mutableListOf<TextLayoutResult>()
            node.config[SemanticsActions.GetTextLayoutResult].action?.invoke(layouts)
            layouts.forEach { layout ->
                val text = layout.layoutInput.text.text
                val lines = 0 until layout.lineCount
                assertTrue("$label cuts the height of \"$text\"", layout.multiParagraph.height <= layout.size.height + 1)
                assertTrue("$label cuts the width of \"$text\"", lines.all { layout.getLineRight(it) - layout.getLineLeft(it) <= layout.size.width + 1 })
                assertTrue("$label breaks a word of \"$text\"", lines.drop(1).all { line ->
                    text[layout.getLineStart(line) - 1].let { it.isWhitespace() || it in "/-" }
                })
            }
        } }
    }

    private fun save(name: String, bitmap: Bitmap) {
        val directory = File(InstrumentationRegistry.getInstrumentation().targetContext.filesDir, "flashcard-ui")
        directory.mkdirs()
        File(directory, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private class Meter(val display: MemoryDisplay, val textEn: String, val spokenEn: String, val textVi: String, val spokenVi: String)

    private companion object {
        val Meters = listOf(
            Meter(MemoryDisplay.Level(MemoryStrength.STRONG, 94), "Strong · 94%", "Strong, 94 percent", "Nhớ chắc · 94%", "Nhớ chắc, 94 phần trăm"),
            Meter(MemoryDisplay.Level(MemoryStrength.FAIR, 89), "Fair · 89%", "Fair, 89 percent", "Tạm nhớ · 89%", "Tạm nhớ, 89 phần trăm"),
            Meter(MemoryDisplay.Level(MemoryStrength.FADING, 68), "Fading · 68%", "Fading, 68 percent", "Sắp quên · 68%", "Sắp quên, 68 phần trăm"),
            Meter(MemoryDisplay.ReviewToday, "Review again today", "Review again today", "Cần ôn lại hôm nay", "Cần ôn lại hôm nay"),
            Meter(MemoryDisplay.NotReviewed, "Not reviewed", "Not reviewed", "Chưa ôn", "Chưa ôn"),
            Meter(MemoryDisplay.Level(MemoryStrength.STRONG, null), "Strong", "Strong", "Nhớ chắc", "Nhớ chắc"),
        )

        fun word(word: String, meaning: String, level: MemoryLevel?, days: Int?, r: Double?) = FlashcardWord(word, "topic", "Family", word,
            meaning, "/$word/", null, null, "https://example.invalid/$word.mp3", null, null, "noun", VocabularyStatus.LEARNING, days, r, level)

        val Words = listOf(
            word("baby", "em bé", MemoryLevel.STRONG, 11, 0.9451),
            word("grandmother", "bà nội, bà ngoại của mình", MemoryLevel.FAIR, 2, 0.8998),
            word("aunt", "cô, dì", MemoryLevel.FORGETTING, 2, 0.6850),
            word("sister", "chị gái", MemoryLevel.FORGETTING, 0, 1.0),
            word("uncle", "chú, bác", MemoryLevel.NOT_REVIEWED, null, null),
            word("cousin", "anh chị em họ", MemoryLevel.FAIR, 2, null),
            word("family", "gia đình", null, 2, null),
        )
        val RowsVi = listOf("baby, em bé, Nhớ chắc, 94 phần trăm", "grandmother, bà nội, bà ngoại của mình, Tạm nhớ, 89 phần trăm",
            "aunt, cô, dì, Sắp quên, 68 phần trăm", "sister, chị gái, Cần ôn lại hôm nay", "uncle, chú, bác, Chưa ôn",
            "cousin, anh chị em họ, Tạm nhớ", "family, gia đình")
        val RowsEn = listOf("baby, em bé, Strong, 94 percent", "grandmother, bà nội, bà ngoại của mình, Fair, 89 percent",
            "aunt, cô, dì, Fading, 68 percent", "sister, chị gái, Review again today", "uncle, chú, bác, Not reviewed",
            "cousin, anh chị em họ, Fair", "family, gia đình")

        fun speaker(word: FlashcardWord, vietnamese: Boolean) = if (vietnamese) "Nghe phát âm ${word.word}" else "Listen to ${word.word}"
    }
}
