package com.nhom21.english_learning_app.features.flashcard

import android.app.UiAutomation
import android.content.ComponentName
import android.graphics.Bitmap
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityManager
import android.accessibilityservice.AccessibilityServiceInfo
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import com.nhom21.english_learning_app.MainActivity
import com.nhom21.english_learning_app.BuildConfig
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** Opt-in: uses dedicated dev accounts supplied in instrumentation arguments, never repo credentials. */
class FlashcardLiveAcceptanceTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()
    private val instrumentation get() = InstrumentationRegistry.getInstrumentation()
    private val automation get() = instrumentation.getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)
    private val receipts = JSONArray()
    private val accessibility = JSONArray()
    private lateinit var fixture: JSONObject
    private lateinit var evidence: File

    @Test fun actualDevPracticeLibraryAndReviewFlow() {
        val requested = InstrumentationRegistry.getArguments().getString("flashcardLive") == "true"
        val fixtureFile = File(instrumentation.targetContext.filesDir, "flashcard-acceptance-private.json")
        assumeTrue("Live dev fixture must be supplied explicitly", requested && fixtureFile.isFile)
        fixture = JSONObject(fixtureFile.readText())
        evidence = File(instrumentation.targetContext.getExternalFilesDir(null), "acceptance/run-${System.currentTimeMillis()}")
        evidence.mkdirs()
        val oldScale = shell("settings get global animator_duration_scale").trim()
        val oldFont = shell("settings get system font_scale").trim()
        val oldAutoRotate = shell("settings get system accelerometer_rotation").trim()
        val oldRotation = shell("settings get system user_rotation").trim()
        try {
            login("a")
            roundOneAddAndUndo()
            tab("Practice")
            val due = api("GET", "/home").getInt("reviewCount")
            assertTrue("A dedicated live fixture needs due cards", due > 0)
            awaitText(if (due == 1) "1 word due" else "$due words due")
            screenshot("practice-light")
            auditTalkBack("practice", listOf("Practice", "Flashcards", "Vocabulary Quiz", "Grammar", "Grammar Quiz", "$due words due"))
            shell("cmd uimode night yes")
            compose.waitForIdle()
            screenshot("practice-dark")
            shell("cmd uimode night no")
            compose.onNodeWithText("Flashcards").performTouchInput { down(center) }
            compose.mainClock.advanceTimeBy(100)
            screenshot("practice-pressed")
            compose.onNodeWithText("Flashcards").performTouchInput { up() }
            awaitText("Search words...")
            compose.onNodeWithContentDescription("Back").performClick()
            shell("settings put global animator_duration_scale 0")
            screenshot("practice-reduced-motion")
            compose.onNodeWithText("Flashcards").performTouchInput { click() }
            awaitText("Search words...")
            shell("settings put global animator_duration_scale 1")
            val firstPage = api("GET", "/flashcards?page=1&limit=20")
            val total = firstPage.getInt("total")
            awaitText("$total words")
            screenshot("library")
            val firstWord = firstPage.getJSONArray("items").getJSONObject(0)
            val topicName = firstWord.getString("topicName")
            waitUntil { compose.onAllNodes(hasText(topicName) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
            auditTalkBack("library", listOf("Back", "Flashcards", "REVIEW TODAY", "Search words...", "All topics", topicName))
            compose.onNode(hasText(topicName) and hasClickAction()).performClick()
            waitUntil { compose.onAllNodes(hasText(topicName) and isSelected()).fetchSemanticsNodes().isNotEmpty() }
            screenshot("library-topic-filter")
            compose.onNode(hasSetTextAction()).performTextReplacement(firstWord.getString("meaning"))
            val query = URLEncoder.encode(firstWord.getString("meaning"), "UTF-8")
            val filtered = api("GET", "/flashcards?topicId=${firstWord.getString("topicId")}&search=$query")
            val filteredTotal = filtered.getInt("total")
            awaitText(if (filteredTotal == 1) "1 word" else "$filteredTotal words")
            compose.onNodeWithText(firstWord.getString("word")).assertExists()
            screenshot("library-search")
            compose.onNodeWithContentDescription("Clear search").performClick()
            compose.activityRule.scenario.onActivity { it.currentFocus?.clearFocus() }
            shell("input keyevent 111")
            compose.onNodeWithText("All topics").performClick()
            awaitText("$total words")
            scrollLibrary("More words")
            compose.onNodeWithText("More words").performClick()
            waitForLibraryRead()
            scrollLibrary("You've reached the end")
            awaitText("You've reached the end")
            screenshot("library-pagination")
            scrollLibrary("REVIEW TODAY")
            compose.onNodeWithText("REVIEW TODAY").performClick()
            awaitText("Flashcard Review")
            val queue = api("GET", "/flashcards/review?page=1&limit=100").getJSONArray("items")
            val labels = listOf("Again", "Hard", "Good", "Easy")
            for (index in 0 until queue.length()) {
                val word = queue.getJSONObject(index).getJSONObject("vocabulary")
                awaitText(word.getString("word"))
                labels.forEach { compose.onAllNodesWithText(it).assertCountEquals(0) }
                if (index == 0) {
                    compose.onAllNodesWithText(word.getString("meaning")).assertCountEquals(0)
                    screenshot("review-front")
                    compose.onNodeWithContentDescription("Play pronunciation for ${word.getString("word")}").performClick()
                    waitUntil {
                        compose.onAllNodes(SemanticsMatcher.expectValue(SemanticsProperties.StateDescription,
                            "Playing pronunciation")).fetchSemanticsNodes().isNotEmpty()
                    }
                    compose.onNodeWithText("SHOW ANSWER").assertExists()
                    auditTalkBack("review-front", listOf(word.getString("word"), "SHOW ANSWER"), forbidden = word.getString("meaning"))
                }
                if (index == 1) shell("settings put global animator_duration_scale 0")
                compose.onNodeWithText("SHOW ANSWER").performScrollTo().performClick()
                awaitText(word.getString("meaning"))
                waitUntil { compose.onAllNodesWithText("Again").fetchSemanticsNodes().isNotEmpty() }
                if (index == 0) {
                    screenshot("review-back")
                    auditTalkBack("review-back", listOf(word.getString("meaning"), "Again", "Hard", "Good", "Easy"))
                }
                if (index == 1) {
                    screenshot("review-reduced-motion")
                    shell("settings put system font_scale 1.3")
                    compose.waitForIdle()
                    compose.onNodeWithText("Hard").performScrollTo()
                    screenshot("review-font-130")
                    shell("settings put system accelerometer_rotation 0")
                    shell("settings put system user_rotation 1")
                    compose.waitForIdle()
                    compose.onNodeWithText("Hard").performScrollTo()
                    screenshot("review-landscape")
                    shell("settings put system user_rotation 0")
                    shell("settings put system font_scale 1.0")
                    shell("settings put global animator_duration_scale 1")
                    compose.waitForIdle()
                }
                val ratingButton = compose.onNodeWithText(labels[index % labels.size]).performScrollTo()
                if (index == 0) ratingButton.performTouchInput { doubleClick() } else ratingButton.performClick()
                if (index + 1 == queue.length()) awaitText("Review complete!")
                else awaitText("SHOW ANSWER")
                receipts.put(JSONObject().put("source", "UI confirmation").put("vocabularyId",word.getString("id"))
                    .put("rating",labels[index % labels.size]).put("doubleTap",index == 0))
            }
            screenshot("review-completion")
            auditTalkBack("completion", listOf("Review complete!", "CONTINUE"))
            compose.onNodeWithText("CONTINUE").performScrollTo().performClick()
            awaitText("You're all caught up!")
            scrollLibrary("REVIEW TODAY")
            compose.onNodeWithText("REVIEW TODAY").assertIsNotEnabled()
            screenshot("library-zero-due")
            assertEquals(0, api("GET", "/home").getInt("reviewCount"))
            // A real stale-CTA race: add a NEW reserve via C1, refresh Home, then rate externally.
            val reserve = fixture.getJSONArray("rounds").getJSONObject(0)
            api("POST", "/rounds/${reserve.getString("roundId")}/vocabulary-action", JSONObject()
                .put("vocabularyId", reserve.getString("reserveVocabularyId")).put("action", "flashcard"))
            compose.onNodeWithText("Refresh").performClick()
            awaitText("1 word due today")
            api("POST", "/flashcards/review", JSONObject()
                .put("vocabularyId", reserve.getString("reserveVocabularyId")).put("rating", "good"))
            compose.onNodeWithText("REVIEW TODAY").performClick()
            awaitText("No words to review")
            screenshot("empty-review")
            compose.onNodeWithContentDescription("Close review").performClick()
            awaitText("Search words...")
            compose.onNodeWithContentDescription("Back").performClick()
            tab("Practice")
            awaitText("You're all caught up!")
            compose.onAllNodes(SemanticsMatcher.expectValue(SemanticsProperties.StateDescription,
                "Words due for review")).assertCountEquals(0)
            screenshot("practice-zero-due")
            tab("Profile")
            compose.onNodeWithText("Đăng xuất").performScrollTo().performClick()
            awaitText("Đăng xuất tài khoản?")
            val confirmations = compose.onAllNodes(hasText("Đăng xuất") and hasClickAction())
            confirmations[confirmations.fetchSemanticsNodes().lastIndex].performClick()
            awaitText("ĐĂNG NHẬP")
            login("b")
            tab("Practice")
            compose.onNodeWithText("Flashcards").performClick()
            awaitText("No flashcards yet")
            screenshot("empty-library-account-b")
            assertEquals(0, api("GET", "/home", account = "b").getInt("flashcardCount"))
            compose.onNodeWithText("GO TO LESSON").performScrollTo().performClick()
            compose.onNode(hasText("Lesson") and isSelectable()).assertIsSelected()
            File(evidence, "live-result.json").writeText(JSONObject().put("passed", true)
                .put("reviewedInUi", queue.length()).put("apiReceipts", receipts)
                .put("talkBackAudits", accessibility).toString(2))
        } finally {
            restore("global", "animator_duration_scale", oldScale)
            restore("system", "font_scale", oldFont)
            restore("system", "accelerometer_rotation", oldAutoRotate)
            restore("system", "user_rotation", oldRotation)
            shell("cmd uimode night no")
            File(evidence, "api-receipts.json").writeText(receipts.toString(2))
            File(evidence, "talkback-runtime.json").writeText(accessibility.toString(2))
        }
    }

    private fun login(account: String) {
        awaitText("ĐĂNG NHẬP")
        compose.onAllNodes(hasSetTextAction())[0].performTextReplacement(fixture.getJSONObject(account).getString("identifier"))
        compose.onAllNodes(hasSetTextAction())[1].performTextReplacement(fixture.getJSONObject(account).getString("password"))
        compose.onNodeWithText("ĐĂNG NHẬP").performScrollTo().performClick()
        waitUntil { compose.onAllNodesWithTag("OwlaBottomBar").fetchSemanticsNodes().isNotEmpty() }
    }
    private fun roundOneAddAndUndo() {
        val reserve = fixture.getJSONArray("rounds").getJSONObject(0)
        tab("Lesson")
        val node = hasContentDescription("Round 1,", substring = true) and hasClickAction()
        waitUntil { compose.onAllNodes(node).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(node).performScrollTo().performClick()
        val start = (hasText("Bắt đầu", substring = true) or hasText("Start", substring = true)) and hasClickAction()
        waitUntil { compose.onAllNodesWithText("Thêm vào Flashcard").fetchSemanticsNodes().isNotEmpty() ||
            compose.onAllNodes(start).fetchSemanticsNodes().isNotEmpty() }
        if (compose.onAllNodes(start).fetchSemanticsNodes().isNotEmpty()) compose.onNode(start).performClick()
        awaitText(reserve.getString("reserveWord"))
        compose.onNodeWithText("Thêm vào Flashcard").performClick()
        awaitText("Đã thêm vào Flashcard")
        compose.onNodeWithText("Hoàn tác").performClick()
        awaitText(reserve.getString("reserveWord"))
        var removed = false
        repeat(20) {
            if (!removed) {
                removed = api("GET", "/flashcards?search=" + URLEncoder.encode(reserve.getString("reserveWord"), "UTF-8")).getInt("total") == 0
                if (!removed) SystemClock.sleep(150)
            }
        }
        assertTrue("Undo of the unreviewed reserve must remove it from the library", removed)
        compose.onNodeWithContentDescription("Close round").performClick()
        awaitText("Thoát bài này?")
        compose.onNodeWithText("Thoát").performClick()
    }
    private fun tab(name: String) { compose.onNode(hasText(name) and isSelectable()).performClick() }
    private fun awaitText(text: String) = waitUntil { compose.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty() }
    private fun waitUntil(condition: () -> Boolean) = compose.waitUntil(30_000, condition)
    private fun scrollLibrary(text: String) { compose.onNode(hasScrollToIndexAction()).performScrollToNode(hasText(text)) }
    private fun waitForLibraryRead() = waitUntil {
        compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.ProgressBarRangeInfo)).fetchSemanticsNodes().isEmpty()
    }

    @Test fun connectionLossBeforeReadsAndAfterCommittedRatingIsHandledSafely() {
        val requested = InstrumentationRegistry.getArguments().getString("flashcardLive") == "true"
        val file = File(instrumentation.targetContext.filesDir, "flashcard-acceptance-private.json")
        assumeTrue("Live dev fixture must be supplied explicitly", requested && file.isFile)
        fixture = JSONObject(file.readText())
        evidence = File(instrumentation.targetContext.getExternalFilesDir(null), "acceptance/fault-${System.currentTimeMillis()}")
        evidence.mkdirs()
        val oldProxy = shell("settings get global http_proxy").trim()
        try {
            login("a")
            val reserve = fixture.getJSONArray("rounds").getJSONObject(1)
            api("POST", "/rounds/${reserve.getString("roundId")}/vocabulary-action", JSONObject()
                .put("vocabularyId",reserve.getString("reserveVocabularyId")).put("action","flashcard"))
            tab("Practice")
            compose.onNodeWithText("Flashcards").performClick()
            awaitText("1 word due today")
            shell("settings put global http_proxy 127.0.0.1:18081")
            SystemClock.sleep(1000)
            compose.onNode(hasSetTextAction()).performTextReplacement("__connection_probe__")
            awaitText("Couldn't load your flashcards. Please try again.")
            compose.onAllNodesWithText("No flashcards yet").assertCountEquals(0)
            screenshot("library-network-error")
            compose.onNodeWithText("Try again").performScrollTo().performClick()
            awaitText("No words found")
            compose.onNodeWithText("Clear filters").performScrollTo().performClick()
            waitForLibraryRead()
            scrollLibrary("More words")
            compose.onNodeWithText("More words").performClick()
            awaitText("Couldn't load more words. Your loaded words are still here.")
            screenshot("library-append-error")
            compose.onNodeWithText("Try again").performScrollTo().performClick()
            waitForLibraryRead()
            scrollLibrary("You've reached the end")
            screenshot("library-append-retry")
            scrollLibrary("REVIEW TODAY")
            compose.onNodeWithText("REVIEW TODAY").performClick()
            awaitText("Couldn't load your flashcards. Please try again.")
            compose.onAllNodesWithText("No words to review").assertCountEquals(0)
            screenshot("review-load-error")
            compose.onNodeWithText("Try again").performClick()
            awaitText("SHOW ANSWER")
            compose.onNodeWithText("SHOW ANSWER").performScrollTo().performClick()
            awaitText("Again")
            compose.onNodeWithText("Good").performScrollTo().performClick()
            awaitText("We couldn't confirm this rating. Return to the library to refresh saved progress. This rating will not be sent again here.")
            assertTrue(compose.onAllNodesWithText("0/1").fetchSemanticsNodes().isNotEmpty())
            compose.onAllNodesWithText("Again").assertCountEquals(0)
            screenshot("rating-response-lost-after-commit")
            assertEquals(0, api("GET", "/home").getInt("reviewCount"))
            shell("settings put global http_proxy :0")
            SystemClock.sleep(500)
            compose.onNodeWithText("Return to library").performScrollTo().performClick()
            awaitText("You're all caught up!")
            screenshot("library-reconciled-after-uncertain-rating")
            File(evidence,"fault-result.json").writeText(JSONObject().put("passed",true)
                .put("progressAfterAmbiguousPost",0).put("backendDueAfterCommit",0).put("apiReceipts",receipts).toString(2))
        } finally {
            shell("settings put global http_proxy :0")
            if (oldProxy != "null" && oldProxy.isNotBlank()) shell("settings put global http_proxy $oldProxy")
            File(evidence,"api-receipts.json").writeText(receipts.toString(2))
        }
    }
    private fun screenshot(name: String) {
        compose.waitForIdle()
        automation.takeScreenshot()?.let { bitmap ->
            File(evidence, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG,100,it) }
        }
    }
    private fun shell(command: String): String = ParcelFileDescriptor.AutoCloseInputStream(
        automation.executeShellCommand(command)).bufferedReader().use { it.readText() }
    private fun restore(area: String, key: String, old: String) {
        shell(if(old == "null" || old.isBlank()) "settings delete $area $key" else "settings put $area $key $old")
    }

    private fun auditTalkBack(name: String, labels: List<String>, forbidden: String? = null) {
        val manager = instrumentation.targetContext.getSystemService(AccessibilityManager::class.java)
        val service = manager.installedAccessibilityServiceList.firstOrNull {
            it.resolveInfo.serviceInfo.packageName == "com.google.android.marvin.talkback"
        }
        if (service == null) {
            accessibility.put(JSONObject().put("screen", name).put("available", false).put("spokenContentVerified", false))
            return
        }
        val info = service.resolveInfo.serviceInfo
        val component = ComponentName(info.packageName, info.name).flattenToString()
        val oldServices = shell("settings get secure enabled_accessibility_services").trim()
        val oldEnabled = shell("settings get secure accessibility_enabled").trim()
        val events = JSONArray()
        val ui = automation
        ui.setOnAccessibilityEventListener { event ->
            if (event.eventType == AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUSED ||
                event.eventType == AccessibilityEvent.TYPE_ANNOUNCEMENT) {
                synchronized(events) { events.put(JSONObject().put("type", event.eventType)
                    .put("text", event.text.joinToString(" ")).put("description", event.contentDescription?.toString())) }
            }
        }
        try {
            shell("settings put secure enabled_accessibility_services $component")
            shell("settings put secure accessibility_enabled 1")
            SystemClock.sleep(1500)
            repeat(2) {
                val root = ui.rootInActiveWindow
                if (root?.packageName?.toString()?.startsWith("com.google.android.marvin.talkback") == true) {
                    shell("input keyevent 4")
                    SystemClock.sleep(300)
                }
            }
            val bound = manager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_SPOKEN).any {
                it.resolveInfo.serviceInfo.packageName == info.packageName
            }
            val audit = JSONObject().put("screen", name).put("available", true).put("serviceBound", bound)
                .put("spokenContentVerified", false)
            val nodes = JSONArray()
            for (label in labels) {
                val root = ui.rootInActiveWindow
                val node = find(root, label)
                nodes.put(JSONObject().put("label", label).put("found", node != null)
                    .put("enabled", node?.isEnabled).put("selected", node?.isSelected)
                    .put("focusAccepted", node?.performAction(AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS)))
                SystemClock.sleep(180)
            }
            val allText = treeText(ui.rootInActiveWindow)
            if (forbidden != null) assertFalse("Front face must not expose its answer to Android accessibility", allText.contains(forbidden))
            audit.put("nodes", nodes).put("events", events)
            accessibility.put(audit)
            screenshot("talkback-$name")
        } finally {
            ui.setOnAccessibilityEventListener(null)
            restore("secure", "enabled_accessibility_services", oldServices)
            restore("secure", "accessibility_enabled", oldEnabled)
        }
    }
    private fun find(node: AccessibilityNodeInfo?, label: String): AccessibilityNodeInfo? {
        if (node == null) return null
        if (node.text?.toString() == label || node.contentDescription?.toString() == label) return node
        for (index in 0 until node.childCount) find(node.getChild(index), label)?.let { return it }
        if (node.text?.toString()?.contains(label) == true) return node
        return null
    }
    private fun treeText(node: AccessibilityNodeInfo?): String = if (node == null) "" else buildString {
        append(node.text); append(' '); append(node.contentDescription)
        for (index in 0 until node.childCount) append(treeText(node.getChild(index)))
    }

    private fun api(method: String, path: String, payload: JSONObject? = null, account: String = "a"): JSONObject {
        val connection = URL(BuildConfig.BASE_URL.trimEnd('/') + path).openConnection() as HttpURLConnection
        connection.requestMethod = method
        connection.connectTimeout = 10_000; connection.readTimeout = 20_000
        connection.setRequestProperty("Authorization", "Bearer " + fixture.getJSONObject(account).getString("token"))
        if (payload != null) {
            connection.doOutput = true; connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(payload.toString().toByteArray()) }
        }
        val code = connection.responseCode
        receipts.put(JSONObject().put("method",method).put("path",path).put("http",code)
            .put("traceId",connection.getHeaderField("X-Request-Id")))
        check(code in 200..299) { "$method $path failed: HTTP $code" }
        return connection.inputStream.bufferedReader().use { JSONObject(it.readText()).getJSONObject("data") }
    }
}
