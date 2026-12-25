package com.nhom21.english_learning_app.features.flashcard

import android.app.UiAutomation
import android.graphics.Bitmap
import android.os.SystemClock
import android.view.accessibility.AccessibilityNodeInfo
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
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
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasStateDescription
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.isSelected
import androidx.compose.ui.test.junit4.StateRestorationTester
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToKey
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.then
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.intl.LocaleList
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.test.platform.app.InstrumentationRegistry
import com.nhom21.english_learning_app.core.navigation.FlashcardLibrary
import com.nhom21.english_learning_app.core.navigation.WordMemoryPage
import com.nhom21.english_learning_app.core.navigation.closeWordMemory
import com.nhom21.english_learning_app.core.navigation.openWordMemory
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import com.nhom21.english_learning_app.domain.model.FlashcardPage
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.FlashcardWord
import com.nhom21.english_learning_app.domain.model.MemoryCurvePoint
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import com.nhom21.english_learning_app.domain.model.MemoryState
import com.nhom21.english_learning_app.domain.model.ReviewHistoryItem
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.VocabularyStatus
import com.nhom21.english_learning_app.domain.model.WordMemory
import com.nhom21.english_learning_app.domain.usecase.GetWordMemoryUseCase
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import java.io.File
import java.util.UUID
import java.util.concurrent.CopyOnWriteArrayList
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class WordMemoryUiTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    private data class Setup(val width: Int, val font: Float, val dark: Boolean, val language: String) {
        val vietnamese get() = language == "vi"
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

    // region States

    /** Size, text size, theme and language, for every state. Images are saved to be looked at. */
    @Test
    fun everyStateIsCompleteInEverySetup() {
        var setup by mutableStateOf(setups.first())
        var case by mutableStateOf(Cases.keys.first())
        compose.mainClock.autoAdvance = false
        compose.setContent {
            Configured(setup, 2600) { key(setup, case) { Box(Modifier.testTag("root")) { WordMemoryScreen(Cases.getValue(case), {}, {}) } } }
        }
        for (current in setups) for ((name, state) in Cases) {
            val label = "$name ${current.name}"
            compose.runOnUiThread { setup = current; case = name }
            compose.mainClock.advanceTimeBy(1_000)
            if (state.content is WordMemoryContent.Ready && name != "not-reviewed") {
                compose.onNodeWithText(if (current.vietnamese) "Xem chi tiết" else "See details").performClick()
                compose.mainClock.advanceTimeBy(1_000)
            }
            assertNoClippedText(label)
            visibleTexts().filter { it !in listOf("home", "nhà, tổ ấm") && it.count(Char::isLetter) > 3 }.forEach { text ->
                assertEquals("$label shows \"$text\"", current.vietnamese, text.any { it in 'À'..'ỹ' })
            }
            if (name.startsWith("forgotten")) assertTrue(label, allTexts().none { "100" in it })
            if (current.width == 320 || current.font == 1f) save("$name-${current.name}", compose.onNodeWithTag("root").captureToImage().asAndroidBitmap())
        }
    }

    /** One line of truth per state, in Vietnamese. */
    @Test
    fun everyStateSaysWhatTheServerSent() {
        var case by mutableStateOf("not-due")
        compose.setContent { Configured(Setup(412, 1f, false, "vi"), 2600) { key(case) { WordMemoryScreen(Cases.getValue(case), {}, {}) } } }
        fun check(name: String, vararg expected: String, absent: List<String> = emptyList()) {
            compose.runOnIdle { case = name }
            val texts = allTexts()
            expected.forEach { assertTrue("$name: \"$it\" missing in $texts", it in texts) }
            absent.forEach { part -> assertTrue("$name: $part in $texts", texts.none { part in it }) }
        }
        check("not-due", "Owla đoán bạn còn nhớ từ này 94%", "Tạm nhớ, 94 phần trăm", "Ôn lại sau 6 ngày · 31/12/2026",
            "Biểu đồ trí nhớ. Hôm nay còn 94 phần trăm. Đến hạn ôn sau 6 ngày.", absent = listOf("Độ bền"))
        check("due-today", "Đến hạn ôn hôm nay", "Biểu đồ trí nhớ. Hôm nay còn 89 phần trăm. Đến hạn ôn hôm nay.")
        check("overdue", "Owla đoán bạn còn nhớ từ này 70%. Ôn lại một chút để nhớ lâu hơn nhé!", "Đã đến hạn từ 18 ngày trước",
            "Biểu đồ trí nhớ. Hôm nay còn 70 phần trăm. Đã đến hạn từ 18 ngày trước.")
        check("forgotten", "Cần ôn lại hôm nay", "Biểu đồ trí nhớ. Cần ôn lại hôm nay.", absent = listOf("100"))
        check("not-reviewed", "Bạn chưa ôn từ này", "Ôn lần đầu để Owla bắt đầu đoán nhé!", absent = listOf("%", "Biểu đồ", "Xem chi tiết"))
        check("no-data", "Ôn lại sau 6 ngày · 31/12/2026", "Xem chi tiết", absent = listOf("%", "Biểu đồ"))
        check("gone", "Từ này không còn trong Flashcard", "Về kho từ")
        check("offline", "Chưa tải được trí nhớ của từ", "Bạn kiểm tra kết nối mạng rồi thử lại nhé.", "Thử lại")
        check("server-error", "Bạn thử lại sau ít phút nhé.", "Thử lại")
        check("refresh-error", "Chưa cập nhật được từ này. Thông tin đang xem vẫn còn đây.", "Owla đoán bạn còn nhớ từ này 94%")
    }

    @Test
    fun detailsExplainTheNumbersAndListTheReviews() {
        var setup by mutableStateOf(Setup(412, 1f, false, "vi"))
        compose.setContent { Configured(setup, 2600) { key(setup) { WordMemoryScreen(Cases.getValue("not-due"), {}, {}) } } }
        compose.onNodeWithText("Xem chi tiết").performClick()
        val vietnamese = visibleTexts()
        for (text in listOf("11 ngày", "2,1/10", "19/12/2026", "17/12/2026", "Owla đoán 90%", "Lần ôn tiếp: sau 11 ngày", "Lần ôn tiếp: sau 2 ngày")) {
            assertTrue("$text missing in $vietnamese", text in vietnamese)
        }
        assertEquals("only the review with a prediction has one", 1, vietnamese.count { "Owla đoán" in it && "từ này" !in it })
        assertTrue("newest first", vietnamese.indexOf("19/12/2026") < vietnamese.indexOf("17/12/2026"))

        compose.runOnIdle { setup = setup.copy(language = "en") }
        compose.onNodeWithText("See details").performClick()
        val english = visibleTexts()
        for (text in listOf("11 days", "2.1/10", "Dec 19, 2026", "Owla guessed 90%", "Review in 6 days · Dec 31, 2026")) {
            assertTrue("$text missing in $english", text in english)
        }
    }

    // endregion

    // region Accessibility

    /** The tree Android hands to TalkBack. */
    @Test
    fun talkBackReadsTheChartAsOneSentence() {
        compose.setContent { Configured(Setup(412, 1f, false, "vi"), 2600) { WordMemoryScreen(Cases.getValue("not-due"), {}, {}) } }
        val chart = "Biểu đồ trí nhớ. Hôm nay còn 94 phần trăm. Đến hạn ôn sau 6 ngày."
        val nodes = accessibilityNodes(chart)
        assertEquals(1, nodes.count { it.contentDescription?.toString() == chart })
        val texts = nodes.flatMap { listOfNotNull(it.contentDescription?.toString(), it.text?.toString()) }
        for (drawn in listOf("50%", "Mục tiêu 90%", "Đến hạn", "Hôm nay · 94%", "Số ngày từ lần ôn gần nhất")) {
            assertTrue("$drawn is a separate stop", drawn !in texts)
        }
        val headings = nodes.filter { it.isHeading }.map { it.text?.toString() }
        assertEquals(listOf("Trí nhớ của từ", "home", "Trí nhớ theo thời gian"), headings)
    }

    @Test
    fun theDetailsButtonSaysWhetherItIsOpen() {
        compose.setContent { Configured(Setup(412, 1f, false, "vi"), 2600) { WordMemoryScreen(Cases.getValue("not-due"), {}, {}) } }
        val button = compose.onNodeWithText("Xem chi tiết")
        assertTrue(hasStateDescription("Đang đóng").matches(button.fetchSemanticsNode()))
        button.performClick()
        assertTrue(hasStateDescription("Đang mở").matches(button.fetchSemanticsNode()))
        compose.onNode(isHeading() and hasExactText("Lịch sử ôn")).assertIsDisplayed()
        button.performClick()
        assertTrue(hasStateDescription("Đang đóng").matches(button.fetchSemanticsNode()))
    }

    // endregion

    @Test
    fun rotationKeepsTheDetailsOpenAndTheScrollPosition() {
        val tester = StateRestorationTester(compose)
        tester.setContent { Configured(Setup(412, 1f, false, "vi"), 500) { WordMemoryScreen(Cases.getValue("not-due"), {}, {}) } }
        compose.onNodeWithText("Xem chi tiết").performScrollTo().performClick()
        compose.onNodeWithText("17/12/2026", useUnmergedTree = true).performScrollTo()
        fun top() = compose.onNodeWithText("17/12/2026", useUnmergedTree = true).assertIsDisplayed().fetchSemanticsNode().boundsInRoot.top
        val before = top()
        tester.emulateSavedInstanceStateRestore()
        assertEquals(before, top(), 1f)
    }

    /** Only the ID is saved. Everything else is read again. */
    @Test
    fun aRestoredActivityShowsTheSameWord() {
        val app = App()
        val tester = StateRestorationTester(compose)
        tester.setContent { app.Content() }
        compose.waitUntil(20_000) { exists("word-0") }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("word-${id(1)}")
        compose.onNode(hasDescriptionStart("word-1,")).performClick()
        compose.waitUntil(20_000) { exists("word-1") && exists("Trí nhớ của từ") }
        tester.emulateSavedInstanceStateRestore()
        compose.waitUntil(20_000) { exists("word-1") && exists("Trí nhớ của từ") }
        compose.onNodeWithContentDescription("Quay lại").performClick()
        compose.waitUntil(20_000) { exists("Nghe phát âm word-1") }
    }

    // region From the library

    @Test
    fun aRowOpensItsWordAndBackLeavesTheLibraryAsItWas() {
        val app = App()
        compose.setContent { app.Content() }
        compose.waitUntil(20_000) { exists("word-0") }
        // Topic chip, search text and a second page.
        compose.onNodeWithText("Food").performClick()
        compose.onNode(hasSetTextAction()).performTextInput("word")
        compose.waitUntil(20_000) { app.server.reads.count { it.startsWith("list") } == 3 }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("append")
        compose.onNodeWithText("Xem thêm từ").performClick()
        compose.waitUntil(20_000) { app.server.reads.last() == "list food word 2" }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("word-${id(30)}")
        val row = "word-30, nghĩa 30, Tạm nhớ, 80 phần trăm"
        fun top() = compose.onNodeWithContentDescription(row).assertIsDisplayed().fetchSemanticsNode().boundsInRoot.top
        val before = top()
        val action = compose.onNodeWithContentDescription(row).fetchSemanticsNode().config[SemanticsActions.OnClick]
        assertEquals("Xem trí nhớ của từ", action.label)
        app.server.reads.clear()

        compose.onNodeWithContentDescription(row).performClick()
        compose.waitUntil(20_000) { exists("Owla đoán bạn còn nhớ từ này 94%") }
        compose.onNodeWithText("word-30").assertIsDisplayed()
        assertEquals(listOf("memory ${id(30)}"), app.server.reads)

        compose.onNodeWithContentDescription("Quay lại").performClick()
        compose.waitUntil(20_000) { exists(row) }
        assertEquals(before, top(), 0.5f)
        assertEquals("nothing is read again", listOf("memory ${id(30)}"), app.server.reads)
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("filters")
        compose.onNode(hasExactText("Food") and isSelected()).assertIsDisplayed()
        compose.onNode(hasSetTextAction()).assertIsDisplayed()
        assertTrue(allTexts().toString(), exists("word"))
    }

    @Test
    fun theSpeakerDoesNotOpenTheWord() {
        val app = App()
        compose.setContent { app.Content() }
        compose.waitUntil(20_000) { exists("word-0") }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("word-${id(1)}")
        compose.onNodeWithContentDescription("Nghe phát âm word-1").performClick()
        compose.waitForIdle()
        assertTrue(app.server.reads.none { it.startsWith("memory") })
        compose.onNodeWithContentDescription("Nghe phát âm word-1").assertIsDisplayed()
    }

    @Test
    fun quickTapsOpenOneScreen() {
        val app = App()
        compose.setContent { app.Content() }
        compose.waitUntil(20_000) { exists("word-0") }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("word-${id(1)}")
        val clicks = listOf("word-0", "word-0", "word-1").map { word ->
            compose.onNode(hasDescriptionStart("$word,")).fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        }
        compose.runOnUiThread { clicks.forEach { it() } }
        compose.waitUntil(20_000) { exists("Owla đoán bạn còn nhớ từ này 94%") }
        assertEquals(listOf("memory ${id(0)}"), app.server.reads.filter { it.startsWith("memory") })
        val back = compose.onNodeWithContentDescription("Quay lại").fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { back(); back() }
        compose.waitUntil(20_000) { exists("word-0") }
    }

    /** Another device removed the word: the screen says so, and the list no longer has it. */
    @Test
    fun aWordThatIsGoneLeavesTheLibrary() {
        val app = App()
        compose.setContent { app.Content() }
        compose.waitUntil(20_000) { exists("word-2") }
        app.server.words.removeAll { it.id == id(1) }
        compose.onNode(hasScrollToIndexAction()).performScrollToKey("word-${id(1)}")
        compose.onNode(hasDescriptionStart("word-1,")).performClick()
        compose.waitUntil(20_000) { exists("Từ này không còn trong Flashcard") }
        compose.onNodeWithText("Về kho từ").performClick()
        compose.waitUntil(20_000) { exists("word-2") && !exists("word-1") }
    }

    /** The library and the word screen with their real ViewModels, routes and guards. Only the server is replaced. */
    private inner class App {
        val server = Server()
        private val tokens = TokenManager(PreferenceDataStoreFactory.create {
            File(InstrumentationRegistry.getInstrumentation().targetContext.cacheDir, "word-memory-${UUID.randomUUID()}.preferences_pb").apply { deleteOnExit() }
        }).also { runBlocking { it.saveToken("test") } }

        @Composable
        fun Content() = Configured(Setup(412, 1f, false, "vi")) {
            val controller: NavHostController = rememberNavController()
            NavHost(controller, FlashcardLibrary, Modifier.fillMaxSize()) {
                composable<FlashcardLibrary> {
                    val library = viewModel { FlashcardLibraryViewModel(server, tokens, createSavedStateHandle(), System::currentTimeMillis) }
                    val state by library.uiState.collectAsState()
                    LifecycleResumeEffect(library) { library.onResume(); onPauseOrDispose {} }
                    FlashcardLibraryScreen(state, 3, false, {}, {}, {}, library::search, library::topic, library::append, library::refresh,
                        library::clearFilters, library::loadTopics) { controller.openWordMemory(it.id) }
                }
                composable<WordMemoryPage> {
                    val library = viewModel<FlashcardLibraryViewModel>(controller.previousBackStackEntry ?: return@composable)
                    WordMemoryRoute(viewModel { WordMemoryViewModel(createSavedStateHandle(), tokens, GetWordMemoryUseCase(server), System::currentTimeMillis) },
                        onBack = controller::closeWordMemory, onWordGone = library::markWordGone)
                }
            }
        }
    }

    private class Server : FlashcardRepository {
        val words = CopyOnWriteArrayList(List(50) { index ->
            FlashcardWord(id(index), if (index < 3) "family" else "food", if (index < 3) "Family" else "Food", "word-$index", "nghĩa $index",
                "/w/", null, null, "https://example.invalid/w.mp3", null, null, "noun", VocabularyStatus.LEARNING, 2, 0.8, MemoryLevel.FAIR)
        })

        /** Every request except the scan for topic chips. */
        val reads = CopyOnWriteArrayList<String>()

        override suspend fun library(session: SessionSnapshot, topicId: String?, search: String?, page: Int, limit: Int): ApiResult<FlashcardPage<FlashcardWord>> {
            if (limit != 100) reads += "list ${topicId.orEmpty()} ${search.orEmpty()} $page"
            val found = words.filter { (topicId == null || it.topicId == topicId) && (search == null || search in it.word) }
            return ApiResult.Success(FlashcardPage(found.drop((page - 1) * limit).take(limit), found.size, page, limit, (found.size + limit - 1) / limit))
        }

        override suspend fun memory(session: SessionSnapshot, vocabularyId: String): ApiResult<WordMemory> {
            reads += "memory $vocabularyId"
            val word = words.find { it.id == vocabularyId } ?: return ApiResult.Failure(ApiFailure(ApiErrorType.NOT_FOUND, "", httpStatus = 404))
            return ApiResult.Success(NotDue.copy(vocabularyId = word.id, word = word.word, meaning = word.meaning))
        }

        override suspend fun review(session: SessionSnapshot, page: Int, limit: Int) = error("Not used")
        override suspend fun rate(session: SessionSnapshot, id: String, rating: FlashcardRating) = error("Not used")
        override suspend fun simulate(session: SessionSnapshot, input: MemorySimulationInput) = error("Not used")
    }

    // endregion

    private fun hasExactText(text: String) = SemanticsMatcher("text is $text") { node ->
        node.config.getOrNull(SemanticsProperties.Text)?.any { it.text == text } == true
    }

    private fun hasDescriptionStart(start: String) = SemanticsMatcher("description starts with $start") { node ->
        node.config.getOrNull(SemanticsProperties.ContentDescription)?.any { it.startsWith(start) } == true
    }

    /** What the screen shows, in order, plus everything accessibility services would read instead. */
    private fun allTexts() = compose.onAllNodes(SemanticsMatcher("any") { true }, useUnmergedTree = true).fetchSemanticsNodes().flatMap { node ->
        node.config.getOrNull(SemanticsProperties.Text).orEmpty().map { it.text } +
            node.config.getOrNull(SemanticsProperties.ContentDescription).orEmpty() +
            listOfNotNull(node.config.getOrNull(SemanticsProperties.EditableText)?.text)
    }

    private fun exists(text: String) = allTexts().any { it == text || it.startsWith("$text,") }

    private fun visibleTexts() = compose.onAllNodes(hasTextLayout(), useUnmergedTree = true).fetchSemanticsNodes()
        .flatMap { it.config[SemanticsProperties.Text] }.map { it.text }

    private fun hasTextLayout() = SemanticsMatcher("has text") {
        it.config.getOrNull(SemanticsActions.GetTextLayoutResult) != null && it.config.getOrNull(SemanticsProperties.Text) != null
    }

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
        File(directory, "word-$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private companion object {
        fun id(index: Int) = "00000000-0000-4000-8000-%012d".format(index)

        /** Real answers of the server for S = 10.96, S = 2.31 and S = 0.1. */
        val Curve = listOf(1.0, 0.9869, 0.975, 0.964, 0.9539, 0.9446, 0.9359, 0.9278, 0.9202, 0.913, 0.9062, 0.8998, 0.8937, 0.8879,
            0.8823, 0.8771, 0.872, 0.8672, 0.8625, 0.8581, 0.8537, 0.8496, 0.8456).mapIndexed(::MemoryCurvePoint)
        val Low = listOf(1.0, 0.6889, 0.6234, 0.5871, 0.5623, 0.5437, 0.5289, 0.5166, 0.5062, 0.4972, 0.4893, 0.4822, 0.4758, 0.4701, 0.4647)
            .mapIndexed(::MemoryCurvePoint)
        val Long = listOf(0 to 1.0, 2 to 0.9115, 5 to 0.8427, 10 to 0.7776, 15 to 0.7376, 20 to 0.7089, 27 to 0.6797)
            .map { MemoryCurvePoint(it.first, it.second) }

        val NotDue = WordMemory(id(0), "home", "nhà, tổ ấm", 0.9, MemoryState(10.96, 2.11, 0.9446), MemoryLevel.FAIR,
            "2026-12-19T03:00:00Z", "2026-12-30T17:00:00Z", 5, 11, Curve, listOf(
                ReviewHistoryItem("2026-12-19T03:00:00Z", ReviewedRating.GOOD, 2, 0.9095, 11),
                ReviewHistoryItem("2026-12-17T03:00:00Z", ReviewedRating.GOOD, null, null, 2)))
        val Forgotten = NotDue.copy(memory = MemoryState(0.1, 8.8, 1.0), memoryLevel = MemoryLevel.FORGETTING, elapsedDays = 0, intervalDays = 0,
            nextReviewAt = "2026-12-24T17:00:00Z", curve = Low, history = listOf(
                ReviewHistoryItem("2026-12-25T03:00:00Z", ReviewedRating.AGAIN, 0, 1.0, 0),
                ReviewHistoryItem("2026-12-25T02:00:00Z", ReviewedRating.HARD, null, null, 1)))

        private fun ready(memory: WordMemory) = WordMemoryUiState(WordMemoryContent.Ready(memory.toDetails()))
        val Cases = linkedMapOf(
            "loading" to WordMemoryUiState(),
            "not-reviewed" to ready(NotDue.copy(memory = null, memoryLevel = MemoryLevel.NOT_REVIEWED, elapsedDays = null, intervalDays = null,
                curve = emptyList(), history = emptyList())),
            "not-due" to ready(NotDue),
            "due-soon" to ready(NotDue.copy(elapsedDays = 10, memory = MemoryState(10.96, 2.11, 0.9062))),
            "due-today" to ready(NotDue.copy(elapsedDays = 11, memory = MemoryState(10.96, 2.11, 0.8998))),
            "overdue" to ready(NotDue.copy(memory = MemoryState(2.31, 2.12, 0.7089), memoryLevel = MemoryLevel.FORGETTING, elapsedDays = 20,
                intervalDays = 2, curve = Long)),
            "beyond-curve" to ready(NotDue.copy(elapsedDays = 800, memory = MemoryState(10.96, 2.11, 0.5312), memoryLevel = MemoryLevel.FORGETTING)),
            "forgotten" to ready(Forgotten),
            "forgotten-yesterday" to ready(Forgotten.copy(elapsedDays = 1, memory = MemoryState(0.1, 8.8, 0.6889))),
            "no-data" to ready(NotDue.copy(memory = null, memoryLevel = null, curve = emptyList())),
            "gone" to WordMemoryUiState(WordMemoryContent.NotFound("owner")),
            "offline" to WordMemoryUiState(WordMemoryContent.Error(ApiErrorType.NETWORK)),
            "server-error" to WordMemoryUiState(WordMemoryContent.Error(ApiErrorType.INTERNAL_ERROR)),
            "refresh-error" to ready(NotDue).copy(refreshError = ApiErrorType.NETWORK),
        )
    }
}
