package com.nhom21.english_learning_app.features.flashcard

import android.accessibilityservice.AccessibilityServiceInfo
import android.app.UiAutomation
import android.content.res.Configuration
import android.graphics.Bitmap
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityManager
import android.view.accessibility.AccessibilityNodeInfo
import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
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
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.then
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.intl.LocaleList
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.IntervalPreview
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard
import com.nhom21.english_learning_app.domain.model.Vocabulary
import com.nhom21.english_learning_app.domain.model.VocabularyStatus
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.practiceColors
import java.io.File
import java.util.Collections
import java.util.Locale
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test

class FlashcardReviewUiTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    private val automation get() = InstrumentationRegistry.getInstrumentation()
        .getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)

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

    @Test
    fun ratingButtonsKeepOneSizeAndNeverClip() {
        var setup by mutableStateOf(setups.first())
        var preview by mutableStateOf<IntervalPreview?>(NewWord)
        compose.setContent {
            Configured(setup) {
                Box(Modifier.fillMaxSize().background(practiceColors().background).padding(16.dp).testTag("root")) {
                    key(setup) { FlashcardRatingButtons(preview, enabled = true) {} }
                }
            }
        }
        setups.forEach { current ->
            compose.runOnIdle { setup = current; preview = null }
            val names = if (current.language == "vi") listOf("Quên", "Khó", "Tốt", "Dễ") else listOf("Again", "Hard", "Good", "Easy")
            val density = compose.onNodeWithTag("root").fetchSemanticsNode().layoutInfo.density.density
            val plain = names.map { compose.onNodeWithText(it) }
            plain.forEach { it.assertHasClickAction() }
            assertNoClippedText(current.name)
            val sizes = plain.map { it.bounds() }
            assertEquals("${current.name}: four equal buttons", 1, sizes.map { it.width.toInt() to it.height.toInt() }.toSet().size)
            assertTrue("${current.name}: touch height", sizes.first().height / density >= 48)
            assertTrue("${current.name}: touch width", sizes.first().width / density >= 48)
            val root = compose.onNodeWithTag("root").bounds()
            assertTrue("${current.name}: inside the screen", sizes.all { it.left >= root.left && it.right <= root.right })
            if (current.font == 2f) assertEquals("${current.name}: two rows", 2, sizes.map { it.top.toInt() }.toSet().size)

            for ((label, intervals) in Previews) {
                compose.runOnIdle { preview = intervals }
                val described = spoken(names, current.language, label).map { compose.onNodeWithContentDescription(it) }
                assertEquals("${current.name} $label: size does not depend on the preview", sizes, described.map { it.bounds() })
                assertNoClippedText("${current.name} $label")
                described.forEachIndexed { index, button -> assertContentFits(button, index, density, "${current.name} $label") }
            }
            compose.runOnIdle { preview = NewWord }
            save("buttons-${current.name}", compose.onNodeWithTag("root").captureToImage().asAndroidBitmap())
        }
    }

    @Test
    fun wideLayoutUsesOneRow() {
        compose.setContent {
            Configured(Setup(700, 1f, false, "vi")) { FlashcardRatingButtons(NewWord, enabled = true) {} }
        }
        assertEquals(1, VietnameseNewWord.map { compose.onNodeWithContentDescription(it).bounds().top }.toSet().size)
    }

    @Test
    fun talkBackReadsOneSentencePerButton() {
        show(reviewing(back = true), "vi")
        VietnameseNewWord.forEach { compose.onNodeWithContentDescription(it).assertHasClickAction() }
        // The tree Android hands to TalkBack: one node per button, and none for the visible texts inside it.
        val spoken = accessibilityTexts()
        VietnameseNewWord.forEach { assertEquals("$it in $spoken", 1, spoken.count { text -> text == it }) }
        listOf("Quên", "Khó", "Tốt", "Dễ", "Hôm nay", "1 ngày", "2 ngày", "8 ngày").forEach {
            assertTrue("$it must not be a separate stop: $spoken", it !in spoken)
        }
    }

    @Test
    fun withoutPreviewOnlyTheNameIsRead() {
        show(reviewing(back = true, preview = null), "vi")
        listOf("Quên", "Khó", "Tốt", "Dễ").forEach { name ->
            val node = compose.onNodeWithText(name).assertHasClickAction().fetchSemanticsNode()
            assertEquals(null, node.config.getOrNull(SemanticsProperties.ContentDescription))
        }
    }

    @Test
    fun buttonsAppearAfterTheFlipAndReportTheirRating() {
        var state by mutableStateOf(reviewing(back = false))
        val rated = mutableListOf<FlashcardRating>()
        compose.setContent {
            Configured(Setup(412, 1f, false, "vi")) {
                FlashcardScreen(state, onFlip = { state = reviewing(back = true) }, onRate = { _, rating -> rated += rating }, {}, {}, {})
            }
        }
        compose.onAllNodesWithDescription(VietnameseNewWord.first()).assertCountEquals(0)
        compose.onNodeWithText("Xem đáp án").performScrollTo().performClick()
        VietnameseNewWord.forEach { compose.onNodeWithContentDescription(it).performScrollTo().performClick() }
        compose.runOnIdle { assertEquals(FlashcardRating.entries, rated) }
    }

    @Test
    fun buttonsStayInPlaceButLockedWhileSavingAndChecking() {
        compose.mainClock.autoAdvance = false
        var state by mutableStateOf(reviewing(back = true))
        compose.setContent { Configured(Setup(412, 1f, false, "vi")) { FlashcardScreen(state, {}, { _, _ -> }, {}, {}, {}) } }
        compose.mainClock.advanceTimeBy(500)
        val before = VietnameseNewWord.map { compose.onNodeWithContentDescription(it).assertIsEnabled().bounds() }

        state = state.copy(phase = ReviewPhase.Submitting(pass(), FlashcardRating.GOOD))
        compose.mainClock.advanceTimeBy(50)
        assertEquals(before, VietnameseNewWord.map { compose.onNodeWithContentDescription(it).assertIsNotEnabled().bounds() })

        state = state.copy(phase = ReviewPhase.Checking(pass()))
        compose.mainClock.advanceTimeBy(250)
        assertEquals(before, VietnameseNewWord.map { compose.onNodeWithContentDescription(it).assertIsNotEnabled().bounds() })
        compose.onAllNodesWithText("Đang kiểm tra từ còn cần ôn…").assertCountEquals(0)
        compose.mainClock.advanceTimeBy(150)
        compose.onAllNodesWithText("Đang kiểm tra từ còn cần ôn…").assertCountEquals(1)
    }

    @Test
    fun headerStaysVisibleAndAllowsExitWhileRatingsAreLocked() {
        var exits = 0
        val state = FlashcardUiState("owner", ReviewPhase.Verifying(pass(), FlashcardRating.HARD, true),
            ReviewProgress().withServerTotal(3))
        compose.setContent {
            Configured(Setup(320, 1.3f, true, "vi"), height = 390) {
                FlashcardScreen(state, {}, { _, _ -> }, {}, { exits++ }, {})
            }
        }

        val context = compose.activity
        val configuration = Configuration(context.resources.configuration).apply {
            setLocale(Locale.forLanguageTag("vi"))
        }
        val closeLabel = context.createConfigurationContext(configuration).getString(R.string.flashcard_close)
        val close = compose.onNodeWithContentDescription(closeLabel)
        val progress = compose.onNodeWithText("0/3")
        val closeBefore = close.assertIsDisplayed().bounds()
        val progressBefore = progress.assertIsDisplayed().bounds()
        val answer = compose.onNodeWithContentDescription(VietnameseNewWord.last())
        val answerBefore = answer.fetchSemanticsNode().positionInRoot
        VietnameseNewWord.forEach {
            compose.onNodeWithContentDescription(it).performScrollTo().assertIsDisplayed().assertIsNotEnabled()
        }
        val answerAfter = answer.fetchSemanticsNode().positionInRoot
        assertTrue(answerAfter.y < answerBefore.y)

        assertEquals(closeBefore, close.assertIsDisplayed().bounds())
        assertEquals(progressBefore, progress.assertIsDisplayed().bounds())
        close.performClick()
        compose.runOnIdle { assertEquals(1, exits) }
    }

    @Test
    fun forgottenPassIsIntroducedAndAnnouncedOnce() {
        var state by mutableStateOf(reviewing(back = false, kind = ReviewPassKind.First))
        compose.setContent { Configured(Setup(412, 1f, false, "vi")) { FlashcardScreen(state, {}, { _, _ -> }, {}, {}, {}) } }
        assertAnnouncement(null)

        state = reviewing(back = false, kind = ReviewPassKind.Forgotten)
        compose.onNodeWithText("Ôn lại từ vừa quên nhé").assertIsDisplayed()
        assertAnnouncement("Ôn lại từ vừa quên nhé")

        // The line belongs to the start of the pass, and a mixed pass never shows it.
        state = reviewing(back = false, kind = ReviewPassKind.Forgotten, position = 1)
        compose.onAllNodesWithText("Ôn lại từ vừa quên nhé").assertCountEquals(0)
        assertAnnouncement(null)
        state = reviewing(back = false, kind = ReviewPassKind.Mixed)
        compose.onAllNodesWithText("Ôn lại từ vừa quên nhé").assertCountEquals(0)
        assertAnnouncement("Vẫn còn từ cần ôn. Bạn ôn tiếp nhé.")
    }

    /** Counts the events Android sends to TalkBack for the live region, including two forgotten passes in a row. */
    @Test
    fun everyNewPassAndTheCompletionSendOneAnnouncement() {
        val spoken = Collections.synchronizedList(mutableListOf<String>())
        val automation = automation
        val manager = compose.activity.getSystemService(AccessibilityManager::class.java)
        // Compose sends these events only to a running screen reader.
        assumeTrue("Turn TalkBack on to run this test",
            manager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_SPOKEN).isNotEmpty())
        var state by mutableStateOf(reviewing(back = false, kind = ReviewPassKind.First))
        compose.setContent { Configured(Setup(412, 1f, false, "vi")) { FlashcardScreen(state, {}, { _, _ -> }, {}, {}, {}) } }
        accessibilityTexts("Xem đáp án")
        automation.setOnAccessibilityEventListener { event ->
            if (event.contentChangeTypes and AccessibilityEvent.CONTENT_CHANGE_TYPE_CONTENT_DESCRIPTION != 0) {
                event.contentDescription?.let { spoken += it.toString() }
            }
        }
        try {
            fun show(next: FlashcardUiState) {
                compose.runOnUiThread { state = next }
                compose.waitForIdle()
                // Compose reports semantics changes to accessibility services in batches.
                SystemClock.sleep(1_000)
            }
            val checking = FlashcardUiState("owner", ReviewPhase.Checking(pass()), ReviewProgress().withServerTotal(3))
            repeat(2) { round ->
                show(checking)
                val pass = pass(ReviewPassKind.Forgotten).copy(generation = 10L + round)
                show(checking.copy(phase = ReviewPhase.Reviewing(pass)))
                show(checking.copy(phase = ReviewPhase.Reviewing(pass, back = true)))
            }
            show(checking)
            compose.mainClock.autoAdvance = false
            show(FlashcardUiState("owner", ReviewPhase.Complete, ReviewProgress().rated("word-0", FlashcardRating.GOOD).withServerTotal(0)))
            compose.mainClock.advanceTimeBy(200)
            SystemClock.sleep(1_000)
        } finally {
            automation.setOnAccessibilityEventListener(null)
        }
        val forgotten = "Ôn lại từ vừa quên nhé"
        assertEquals(listOf(forgotten, forgotten, "Ôn xong rồi! Bạn đã ôn xong 1 từ trong phiên này. Giỏi lắm!"),
            spoken.filter { it.startsWith("Ôn ") })
    }

    /** Every phase in every setup: its text is complete and its action is reachable by scrolling. */
    @Test
    fun everyPhaseIsReadableInEverySetup() {
        fun retryLabel(language: String): String {
            val context = compose.activity
            val configuration = Configuration(context.resources.configuration).apply {
                setLocale(Locale.forLanguageTag(language))
            }
            return context.createConfigurationContext(configuration).getString(R.string.state_retry)
        }
        val retryEnglish = retryLabel("en")
        val retryVietnamese = retryLabel("vi")
        val offline = ApiFailure(ApiErrorType.NETWORK, "")
        val rated = ReviewProgress().withServerTotal(3).rated("word-0", FlashcardRating.GOOD)
        val cases = listOf(
            Case("loading", FlashcardUiState("owner"), emptyList(), emptyList()),
            Case("reviewing-front", reviewing(false), listOf("SHOW ANSWER"), listOf("Xem đáp án")),
            Case("reviewing-back", reviewing(true), listOf("How well did you remember?"), listOf("Bạn nhớ từ này thế nào?")),
            Case("submitting", FlashcardUiState("owner", ReviewPhase.Submitting(pass(), FlashcardRating.GOOD), rated),
                listOf("Saving your rating…"), listOf("Đang lưu kết quả…")),
            Case("rejected", FlashcardUiState("owner", ReviewPhase.Reviewing(pass(), true, RejectedRating(FlashcardRating.GOOD, offline)), rated),
                listOf("TRY AGAIN", "Return to library"), listOf("Thử lại", "Về kho từ")),
            Case("unconfirmed", FlashcardUiState("owner", ReviewPhase.Unconfirmed(pass(), FlashcardRating.GOOD), rated),
                listOf("CHECK AGAIN", "Return to library"), listOf("Kiểm tra lại", "Về kho từ")),
            Case("checking", FlashcardUiState("owner", ReviewPhase.Checking(null), rated),
                listOf("Checking for words still to review…"), listOf("Đang kiểm tra từ còn cần ôn…")),
            Case("check-failed", FlashcardUiState("owner", ReviewPhase.CheckFailed(offline), rated),
                listOf("Your ratings are saved.", retryEnglish, "Return to library"), listOf("Kết quả đã lưu.", retryVietnamese, "Về kho từ")),
            Case("verifying", FlashcardUiState("owner", ReviewPhase.Verifying(pass(), FlashcardRating.GOOD, false), rated),
                listOf("Checking whether your rating was saved…"), listOf("Đang kiểm tra lượt ôn vừa rồi…")),
            Case("not-saved", FlashcardUiState("owner", ReviewPhase.Reviewing(pass(), back = true, notSaved = true), rated),
                listOf("Your last rating wasn’t saved. Please choose again."), listOf("Lượt vừa rồi chưa được lưu, bạn chọn lại nhé.")),
            Case("load-failed", FlashcardUiState("owner", ReviewPhase.LoadFailed(offline)), listOf(retryEnglish), listOf(retryVietnamese)),
            Case("empty", FlashcardUiState("owner", ReviewPhase.Empty), listOf("No words to review", "GO TO LESSON"), listOf("Chưa có từ cần ôn", "Đến Lesson")),
            Case("complete", FlashcardUiState("owner", ReviewPhase.Complete, rated.withServerTotal(0)),
                listOf("Review complete!", "Great job! You reviewed 1 word in this session.", "CONTINUE"),
                listOf("Ôn xong rồi!", "Bạn đã ôn xong 1 từ trong phiên này. Giỏi lắm!", "Tiếp tục")),
            Case("complete-none", FlashcardUiState("owner", ReviewPhase.Complete, ReviewProgress().rated("word-0", FlashcardRating.AGAIN)),
                listOf("You finished this review. The words you forgot will come back soon."),
                listOf("Bạn đã ôn hết lượt này. Những từ vừa quên sẽ sớm quay lại nhé.")),
        )
        // Spinners and the mascot never stop, so the clock is moved by hand.
        compose.mainClock.autoAdvance = false
        var setup by mutableStateOf(setups.first())
        var case by mutableStateOf(cases.first())
        compose.setContent {
            Configured(setup) {
                Box(Modifier.testTag("root")) { key(setup, case) { FlashcardScreen(case.state, {}, { _, _ -> }, {}, {}, {}) } }
            }
        }
        for (current in setups) for (next in cases) {
            compose.runOnUiThread { setup = current; case = next }
            compose.mainClock.advanceTimeBy(600)
            val label = "${next.name} ${current.name}"
            (if (current.language == "vi") next.vietnamese else next.english).forEach { text ->
                val hidden = compose.onNodeWithText(text).fetchSemanticsNode().let { it.positionInRoot.y + it.size.height } -
                    compose.onNodeWithTag("root").bounds().bottom
                if (hidden > 0) {
                    compose.onNode(hasScrollAction()).performSemanticsAction(SemanticsActions.ScrollBy) { it(0f, hidden) }
                    compose.mainClock.advanceTimeBy(1_000)
                }
                compose.onNodeWithText(text).assertIsDisplayed()
            }
            assertNoClippedText(label)
            if (current.font != 1f || next.name == "reviewing-back") {
                save("screen-$label".replace(' ', '-'), compose.onNodeWithTag("root").captureToImage().asAndroidBitmap())
            }
        }
    }

    private class Case(val name: String, val state: FlashcardUiState, val english: List<String>, val vietnamese: List<String>)

    private fun accessibilityTexts(expected: String = VietnameseNewWord.first()): List<String> {
        compose.waitForIdle()
        fun AccessibilityNodeInfo.collect(): List<String> = listOfNotNull(contentDescription?.toString(), text?.toString()) +
            (0 until childCount).flatMap { getChild(it)?.collect().orEmpty() }
        var texts = emptyList<String>()
        val deadline = SystemClock.uptimeMillis() + 20_000
        while (expected !in texts && SystemClock.uptimeMillis() < deadline) {
            SystemClock.sleep(200)
            texts = automation.rootInActiveWindow?.collect().orEmpty()
        }
        return texts
    }

    private fun show(state: FlashcardUiState, language: String) = compose.setContent {
        Configured(Setup(412, 1f, false, language)) { FlashcardScreen(state, {}, { _, _ -> }, {}, {}, {}) }
    }

    private fun assertAnnouncement(expected: String?) {
        val region = SemanticsMatcher("the 1dp live region") {
            it.config.getOrNull(SemanticsProperties.LiveRegion) != null && it.config.getOrNull(SemanticsProperties.Text) == null
        }
        val described = compose.onNode(region).fetchSemanticsNode().config.getOrNull(SemanticsProperties.ContentDescription)
        assertEquals(expected?.let(::listOf), described)
    }

    private fun androidx.compose.ui.test.junit4.ComposeTestRule.onAllNodesWithDescription(text: String) =
        onAllNodes(hasContentDescription(text))

    private fun hasTextLayout() = SemanticsMatcher("has text") {
        it.config.getOrNull(SemanticsActions.GetTextLayoutResult) != null && it.config.getOrNull(SemanticsProperties.Text) != null
    }

    private fun SemanticsNodeInteraction.bounds(): Rect = fetchSemanticsNode().boundsInRoot

    private fun assertNoClippedText(label: String) = compose.onAllNodes(hasTextLayout(), useUnmergedTree = true).fetchSemanticsNodes().let { nodes ->
        compose.runOnUiThread { nodes.forEach { node ->
            val layouts = mutableListOf<TextLayoutResult>()
            node.config[SemanticsActions.GetTextLayoutResult].action?.invoke(layouts)
            layouts.forEach { assertComplete(it, label) }
        } }
    }

    /** [TextLayoutResult.hasVisualOverflow] also reports text that was merely given more width than it needed. */
    private fun assertComplete(layout: TextLayoutResult, label: String) {
        val text = layout.layoutInput.text.text
        val lines = 0 until layout.lineCount
        val size = "size ${layout.size}, text ${layout.multiParagraph.width} x ${layout.multiParagraph.height}"
        assertTrue("$label cuts the height of \"$text\": $size", layout.multiParagraph.height <= layout.size.height + 1)
        assertTrue("$label cuts the width of \"$text\": $size", lines.all { layout.getLineRight(it) - layout.getLineLeft(it) <= layout.size.width + 1 })
        // The studied word is set in display size and may be wider than a 320dp screen at 200%.
        if (text != LongWord) assertTrue("$label breaks a word of \"$text\"", lines.drop(1).all { line ->
            val start = layout.getLineStart(line)
            text[start - 1].isWhitespace() || text[start - 1] in "/-"
        })
    }

    /** The label and the interval must leave at least 5dp of the face above and below them. */
    private fun assertContentFits(button: SemanticsNodeInteraction, index: Int, density: Float, label: String) {
        val image = button.captureToImage().asAndroidBitmap().copy(Bitmap.Config.ARGB_8888, false)
        val face = Faces[index]
        val margin = (5 * density).toInt()
        // Skip the rounded corners, and one row for the anti-aliased edge.
        val columns = (image.width / 4 until image.width * 3 / 4)
        for (row in (1..margin) + (image.height - 1 - margin until image.height - 1)) {
            for (column in columns) assertEquals("$label: button $index row $row of ${image.height}", face, image.getPixel(column, row))
        }
    }

    private fun save(name: String, bitmap: Bitmap) {
        val directory = File(InstrumentationRegistry.getInstrumentation().targetContext.filesDir, "flashcard-ui")
        directory.mkdirs()
        File(directory, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private companion object {
        const val LongWord = "neighborhood"
        val NewWord = IntervalPreview(0, 1, 2, 8)
        val Previews = listOf("new" to NewWord, "long" to IntervalPreview(29, 364, 365, 3650))
        val VietnameseNewWord = listOf("Quên, ôn lại hôm nay", "Khó, ôn lại sau 1 ngày", "Tốt, ôn lại sau 2 ngày", "Dễ, ôn lại sau 8 ngày")
        val Faces = listOf(OwlaColors.DangerBase, PracticePalette.AccentFace, PracticePalette.PrimaryFace, PracticePalette.SuccessFace).map { it.toArgb() }

        fun spoken(names: List<String>, language: String, preview: String): List<String> = names.zip(when (language to preview) {
            "vi" to "new" -> listOf("ôn lại hôm nay", "ôn lại sau 1 ngày", "ôn lại sau 2 ngày", "ôn lại sau 8 ngày")
            "vi" to "long" -> listOf("ôn lại sau 29 ngày", "ôn lại sau 12 tháng", "ôn lại sau 1 năm", "ôn lại sau 10 năm")
            "en" to "new" -> listOf("review again today", "review again in 1 day", "review again in 2 days", "review again in 8 days")
            else -> listOf("review again in 29 days", "review again in 12 months", "review again in 1 year", "review again in 10 years")
        }) { name, interval -> "$name, $interval" }

        fun pass(kind: ReviewPassKind = ReviewPassKind.First, position: Int = 0, preview: IntervalPreview? = NewWord) = ReviewPass(
            generation = kind.ordinal + 1L, kind = kind, position = position,
            cards = List(3) { index -> ReviewFlashcard(
                Vocabulary("word-$index", "topic", "level", LongWord, "khu dân cư, hàng xóm láng giềng", "noun", "/ˈneɪbərhʊd/",
                    "We live in a quiet neighborhood.", null, "https://example.invalid/a.mp3", VocabularyStatus.IN_FLASHCARD, true),
                0, 0, 2.5, null, "2026-12-25T00:00:00Z", intervalPreview = preview,
            ) },
        )

        fun reviewing(back: Boolean, kind: ReviewPassKind = ReviewPassKind.First, position: Int = 0, preview: IntervalPreview? = NewWord) =
            FlashcardUiState("owner", ReviewPhase.Reviewing(pass(kind, position, preview), back), ReviewProgress().withServerTotal(3))
    }
}
