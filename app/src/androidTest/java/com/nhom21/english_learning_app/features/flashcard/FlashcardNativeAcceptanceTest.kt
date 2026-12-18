package com.nhom21.english_learning_app.features.flashcard

import android.accessibilityservice.AccessibilityServiceInfo
import android.app.UiAutomation
import android.content.ComponentName
import android.graphics.Bitmap
import android.graphics.Rect
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.AudioPlaybackConfiguration
import android.os.Bundle
import android.os.Handler
import android.os.HandlerThread
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityManager
import android.view.accessibility.AccessibilityNodeInfo
import android.view.InputDevice
import android.view.MotionEvent
import androidx.test.platform.app.InstrumentationRegistry
import com.nhom21.english_learning_app.BuildConfig
import com.nhom21.english_learning_app.MainActivity
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.InetSocketAddress
import java.net.Proxy
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import androidx.lifecycle.ViewModelStore
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.usecase.GetFlashcardReviewUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitFlashcardRatingUseCase
import dagger.hilt.android.EntryPointAccessors
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test

/** Real UI and HTTP acceptance without Espresso's idle requirement on animated Lesson. */
@androidx.test.filters.SdkSuppress(minSdkVersion = 30)
class FlashcardNativeAcceptanceTest {
    private val instrumentation get() = InstrumentationRegistry.getInstrumentation()
    private val ui get() = instrumentation.getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES)
    private lateinit var fixture: JSONObject
    private lateinit var evidence: File
    private val receipts = JSONArray()
    private val audits = JSONArray()

    private fun prepare(kind: String, launchUi: Boolean = true) {
        val file = File(instrumentation.targetContext.filesDir, "flashcard-acceptance-private.json")
        assumeTrue("Native playback-state audit requires API 30+", android.os.Build.VERSION.SDK_INT >= 30)
        assumeTrue("Dedicated dev fixture and opt-in required", file.isFile &&
            InstrumentationRegistry.getArguments().getString("flashcardLive") == "true")
        fixture = JSONObject(file.readText())
        evidence = File(instrumentation.targetContext.getExternalFilesDir(null), "acceptance/native-$kind-${System.currentTimeMillis()}")
        evidence.mkdirs()
        if (launchUi) {
            step("Launching the real MainActivity through Android ActivityManager")
            shell("am start -n ${instrumentation.targetContext.packageName}/${MainActivity::class.java.name}")
            step("ActivityManager accepted launch")
        }
    }

    @Test fun actualDevPracticeLibraryAndReviewFlow() {
        prepare("live")
        val original = snapshotSettings()
        try {
            login("a")
            val skipRound = InstrumentationRegistry.getArguments().getString("flashcardSkipRound") == "true"
            if (!skipRound) {
            click("Lesson")
            click("Round 1,", substring = true)
            startRound()
            await("Thêm vào Flashcard")
            click("Thêm vào Flashcard")
            await("Đã thêm vào Flashcard")
            screenshot("round-one-added")
            click("Hoàn tác")
            await("Thêm vào Flashcard")
            val reserve = fixture.getJSONArray("rounds").getJSONObject(0)
            awaitCondition { api("GET", "/flashcards?search=" + java.net.URLEncoder.encode(reserve.getString("reserveWord"), "UTF-8")).getInt("total") == 0 }
            click("Thêm vào Flashcard")
            await("Đã thêm vào Flashcard")
            click("Close round")
            click("Thoát")
            } else step("Round 1 scenario separated; continuing the independent Flashcard acceptance")
            click("Practice")
            val due = api("GET", "/home").getInt("reviewCount")
            assertTrue(due > 0)
            await("$due words due")
            screenshot("practice-light")
            pressTileForScreenshot()
            talkBack("practice", listOf("Practice", "Flashcards", "Review your saved words", "$due words due",
                "Vocabulary Quiz", "Grammar", "Coming soon", "Grammar Quiz"))
            shell("cmd uimode night yes"); SystemClock.sleep(800)
            screenshot("practice-dark")
            shell("cmd uimode night no"); SystemClock.sleep(500)
            shell("settings put global animator_duration_scale 0")
            screenshot("practice-reduced-motion")
            click("Flashcards")
            await("Search words...")
            shell("settings put global animator_duration_scale 1")
            val library = api("GET", "/flashcards?page=1&limit=20")
            val total = library.getInt("total")
            await("$total words")
            screenshot("library")
            if (!skipRound) {
                await(fixture.getJSONArray("rounds").getJSONObject(0).getString("reserveWord"))
                screenshot("round-added-in-library")
            }
            val first = library.getJSONArray("items").getJSONObject(0)
            playPronunciation(first.getString("word"))
            screenshot("library-audio-playing")
            val topic = first.getString("topicName")
            talkBack("library", listOf("Back", "Flashcards", "REVIEW TODAY", "Search words...", "All topics", topic,
                first.getString("word"), first.getString("meaning"), "Play pronunciation for ${first.getString("word")}"))
            click(topic, selectable = true)
            awaitCondition { nodes(root()).filter { matches(it, topic, false) }.any {
                val chip = clickable(it) ?: it
                chip.isSelected || (chip.isCheckable && chip.isChecked)
            } }
            screenshot("library-topic-filter")
            setText(first.getString("meaning"))
            val query = java.net.URLEncoder.encode(first.getString("meaning"), "UTF-8")
            val filtered = api("GET", "/flashcards?topicId=${first.getString("topicId")}&search=$query").getInt("total")
            await(if (filtered == 1) "1 word" else "$filtered words")
            await(first.getString("word"))
            screenshot("library-search")
            click("Clear search")
            shell("input keyevent 111")
            click("All topics")
            await("$total words")
            click("More words")
            reveal("You've reached the end")
            screenshot("library-pagination")
            click("REVIEW TODAY", backwards = true)
            await("Flashcard Review")
            val queue = api("GET", "/flashcards/review?limit=100").getJSONArray("items")
            val ratings = listOf("Again", "Hard", "Good", "Easy")
            for (index in 0 until queue.length()) {
                val word = queue.getJSONObject(index).getJSONObject("vocabulary")
                await("SHOW ANSWER")
                await(word.getString("word"))
                assertFalse(treeText(root()).contains(word.getString("meaning")))
                ratings.forEach { assertNull(find(it)) }
                var flipped = false
                if (index == 0) {
                    screenshot("review-front")
                    playPronunciation(word.getString("word"))
                    assertNotNull(find("SHOW ANSWER"))
                    flipped = talkBack("review-front", listOf("Close review", word.getString("word"),
                        "Play pronunciation for ${word.getString("word")}", "SHOW ANSWER"), word.getString("meaning"), "SHOW ANSWER")
                }
                if (index == 1) shell("settings put global animator_duration_scale 0")
                if (!flipped) click("SHOW ANSWER")
                await(word.getString("meaning")); await("Again")
                if (index == 0) {
                    screenshot("review-back")
                    talkBack("review-back", listOf(word.getString("meaning"), "Again", "Hard", "Good", "Easy"))
                }
                if (index == 1) {
                    screenshot("review-reduced-motion")
                    shell("settings put system font_scale 1.3"); SystemClock.sleep(800)
                    scrollToEnd(); screenshot("review-font-130")
                    shell("settings put system accelerometer_rotation 0")
                    shell("settings put system user_rotation 1"); SystemClock.sleep(1000)
                    scrollToEnd(); screenshot("review-landscape")
                    shell("settings put system user_rotation 0")
                    shell("settings put system font_scale 1.0")
                    shell("settings put global animator_duration_scale 1"); SystemClock.sleep(700)
                }
                val button = reveal(ratings[index % 4])
                val target = clickable(button) ?: error("Rating must be actionable")
                assertTrue(target.performAction(AccessibilityNodeInfo.ACTION_CLICK))
                if (index == 0) target.performAction(AccessibilityNodeInfo.ACTION_CLICK)
                await(if (index == queue.length() - 1) "Review complete!" else "SHOW ANSWER")
                receipts.put(JSONObject().put("source", "native UI confirmation")
                    .put("account", fixture.optString("acceptanceOwner", "a")).put("vocabularyId", word.getString("id"))
                    .put("rating", ratings[index % 4]).put("rapidSecondAccessibleClick", index == 0))
            }
            screenshot("review-completion")
            talkBack("completion", listOf("Review complete!", "CONTINUE"))
            click("CONTINUE")
            await("You're all caught up!")
            assertEquals(0, api("GET", "/home").getInt("reviewCount"))
            assertFalse((clickable(reveal("REVIEW TODAY", backwards = true)) ?: awaitNode("REVIEW TODAY")).isEnabled)
            screenshot("library-zero-due")
            val emptyReserve = fixture.getJSONArray("rounds").getJSONObject(1)
            addReserve(emptyReserve)
            click("Refresh"); await("1 word due today")
            api("POST", "/flashcards/review", JSONObject().put("vocabularyId", emptyReserve.getString("reserveVocabularyId")).put("rating", "good"))
            click("REVIEW TODAY"); await("No words to review")
            screenshot("empty-review")
            click("GO TO LESSON"); await("Lesson")
            click("Practice"); click("Flashcards"); await("Search words...")
            click("Back"); await("You're all caught up!")
            screenshot("practice-zero-due")
            click("Profile"); click("Đăng xuất")
            await("Đăng xuất tài khoản?")
            click("Đăng xuất", last = true)
            login("b")
            click("Practice"); click("Flashcards"); await("No flashcards yet")
            screenshot("empty-library-account-b")
            assertEquals(0, api("GET", "/home", account = "b").getInt("flashcardCount"))
            click("GO TO LESSON"); await("Lesson")
            File(evidence, "live-result.json").writeText(JSONObject().put("passed", true)
                .put("roundScenarioSeparated", skipRound).put("account", fixture.optString("acceptanceOwner", "a"))
                .put("reviewedInUi", queue.length())
                .put("apiReceipts", receipts).put("talkBackAudits", audits).toString(2))
        } finally {
            saveEvidence(); restoreSettings(original)
        }
    }

    @Test fun zeroDueAndEmptyLibraryRemainIsolatedAcrossLogout() {
        prepare("empty")
        val original = snapshotSettings()
        try {
            login("a")
            val home = api("GET", "/home")
            assertEquals(0, home.getInt("reviewCount"))
            assertTrue(home.getInt("flashcardCount") > 0)
            click("Practice"); await("You're all caught up!")
            screenshot("practice-zero-due")
            click("Flashcards"); await("Search words..."); await("You're all caught up!")
            screenshot("library-zero-due")
            click("Back"); logout(); login("b")
            click("Practice"); click("Flashcards"); await("No flashcards yet")
            assertEquals(0, api("GET", "/home", account = "b").getInt("flashcardCount"))
            screenshot("empty-library-account-b")
            click("GO TO LESSON"); await("Lesson")
            File(evidence, "empty-result.json").writeText(JSONObject().put("passed", true)
                .put("ownerAHasSavedWordsWithZeroDue", true).put("ownerBEmpty", true).toString(2))
        } finally { saveEvidence(); restoreSettings(original) }
    }

    @Test fun connectionLossBeforeReadsAndAfterCommittedRatingIsHandledSafely() {
        prepare("fault")
        val original = snapshotSettings()
        try {
            login("a")
            addReserve(fixture.getJSONArray("rounds").getJSONObject(2))
            click("Practice"); click("Flashcards"); await("1 word due today")
            shell("settings put global http_proxy 127.0.0.1:18081"); SystemClock.sleep(800)
            setText("__connection_probe__")
            await("Couldn't load your flashcards. Please try again.")
            assertNull(find("No flashcards yet")); screenshot("library-network-error")
            click("Try again"); await("No words found")
            click("Clear filters"); click("More words")
            await("Couldn't load more words. Your loaded words are still here.")
            screenshot("library-append-error")
            click("Try again"); reveal("You've reached the end"); screenshot("library-append-retry")
            click("REVIEW TODAY", backwards = true)
            await("Couldn't load your flashcards. Please try again.")
            assertNull(find("No words to review")); screenshot("review-load-error")
            click("Try again"); click("SHOW ANSWER"); click("Good")
            await("We couldn't confirm this rating. Return to the library to refresh saved progress. This rating will not be sent again here.")
            assertNotNull(reveal("0/1", backwards = true)); assertNull(find("Again"))
            screenshot("rating-progress-not-advanced")
            reveal("We couldn't confirm this rating. Return to the library to refresh saved progress. This rating will not be sent again here.")
            screenshot("rating-response-lost-after-commit")
            assertEquals(0, api("GET", "/home").getInt("reviewCount"))
            shell("settings put global http_proxy 127.0.0.1:18082"); SystemClock.sleep(500)
            click("Return to library"); await("You're all caught up!")
            screenshot("library-reconciled-after-uncertain-rating")
            File(evidence, "fault-result.json").writeText(JSONObject().put("passed", true)
                .put("progressAfterAmbiguousPost", 0).put("backendDueAfterCommit", 0).put("apiReceipts", receipts).toString(2))
        } finally { saveEvidence(); restoreSettings(original) }
    }

    @Test fun realHiltRepositoryAndViewModelPreloadMultiplePagesBeforeRatingShrinksDue() {
        prepare("vm", launchUi = false)
        val dependencies = EntryPointAccessors.fromApplication(instrumentation.targetContext.applicationContext,
            FlashcardAcceptanceDependencies::class.java)
        val tokens = dependencies.flashcardTokenManager()
        runBlocking { tokens.saveToken(fixture.getJSONObject("c").getString("token")) }
        val initial = api("GET", "/flashcards/review?limit=100", account = "c")
        val initialIds = (0 until initial.getJSONArray("items").length()).map {
            initial.getJSONArray("items").getJSONObject(it).getJSONObject("vocabulary").getString("id")
        }
        assertTrue("A real multi-page fixture must exceed test page size", initialIds.size > 3)
        val pages = mutableListOf<Int>()
        val posted = mutableListOf<String>()
        val real = dependencies.flashcardRepository()
        val observed = object : FlashcardRepository by real {
            override suspend fun review(session: SessionSnapshot, page: Int, limit: Int) =
                real.review(session,page,limit).also { pages.add(page) }
            override suspend fun rate(session: SessionSnapshot, id: String, rating: FlashcardRating) =
                real.rate(session,id,rating).also { posted.add(id) }
        }
        lateinit var vm: FlashcardViewModel
        val store = ViewModelStore()
        instrumentation.runOnMainSync {
            vm = FlashcardViewModel(tokens,GetFlashcardReviewUseCase(observed),SubmitFlashcardRatingUseCase(observed),3)
            store.put("real-vm-smoke",vm)
        }
        try {
            awaitCondition { !vm.uiState.value.loading }
            assertNull(vm.uiState.value.error)
            assertEquals(initialIds,vm.uiState.value.cards.map { it.vocabulary.id })
            val expectedPages = (initialIds.size + 2) / 3
            assertEquals((1..expectedPages).toList(),pages)
            val ratings = FlashcardRating.entries
            for (index in initialIds.indices) {
                val key = checkNotNull(vm.uiState.value.cardKey)
                instrumentation.runOnMainSync { vm.flip(key); vm.rate(key,ratings[index % ratings.size]) }
                awaitCondition { !vm.uiState.value.submitting }
                assertEquals(index + 1,vm.uiState.value.reviewed)
                val saved = checkNotNull(vm.uiState.value.lastReceipt)
                assertEquals(initialIds[index],saved.vocabularyId)
                receipts.put(JSONObject().put("source","real VM confirmation").put("account","c")
                    .put("vocabularyId",saved.vocabularyId).put("rating",ratings[index % ratings.size].name.lowercase())
                    .put("repetitionCount",saved.repetitionCount).put("intervalDays",saved.intervalDays)
                    .put("easeFactor",saved.easeFactor).put("nextReviewAt",saved.nextReviewAt)
                    .put("status",saved.status.name).put("serverStreak",saved.streak.current))
                assertEquals((1..expectedPages).toList(),pages)
            }
            assertTrue(vm.uiState.value.complete)
            assertEquals(initialIds,posted)
            val home = api("GET","/home",account="c")
            File(evidence,"vm-result.json").writeText(JSONObject().put("passed",true)
                .put("testPageSize",3).put("productionPageSizeUnchanged",100).put("initialIds",JSONArray(initialIds))
                .put("requestedPages",JSONArray(pages)).put("confirmedRatings",vm.uiState.value.reviewed)
                .put("backendDueAfter",home.getInt("reviewCount")).put("receipts",receipts).toString(2))
        } finally {
            instrumentation.runOnMainSync { store.clear() }
            saveEvidence()
        }
    }

    @Test fun lateOwnerAHomeCannotOverwriteOwnerB() {
        prepare("session")
        val original = snapshotSettings()
        val reserve = fixture.getJSONArray("rounds").getJSONObject(0)
        var added = false
        var passed = false
        try {
            login("a")
            addReserve(reserve); added = true
            assertEquals(1, api("GET", "/home").getInt("reviewCount"))
            click("Practice"); click("Flashcards"); await("1 word due today")
            control("arm-home-delay", "POST")
            click("Refresh")
            awaitCondition { control("home-delay-status").getBoolean("holding") }
            screenshot("owner-a-home-response-held")
            click("Back")
            logout()
            login("b")
            click("Practice"); await("You're all caught up!")
            awaitCondition {
                val status = control("home-delay-status")
                status.getBoolean("released") && status.getBoolean("ownerBHomeSeen")
            }
            SystemClock.sleep(1500)
            await("You're all caught up!")
            assertFalse(nodes(root()).any { it.stateDescription?.toString() == "Words due for review" })
            screenshot("owner-b-practice-after-late-a")
            click("Flashcards"); await("No flashcards yet"); await("You're all caught up!")
            screenshot("owner-b-library-after-late-a")
            assertEquals(0, api("GET", "/home", account = "b").getInt("reviewCount"))
            passed = true
        } finally {
            val released = runCatching { control("release-home-delay", "POST") }.isSuccess
            val cleaned = !added || runCatching { api("POST", "/rounds/${reserve.getString("roundId")}/vocabulary-action",
                JSONObject().put("vocabularyId", reserve.getString("reserveVocabularyId")).put("action", "skip")) }.isSuccess
            File(evidence, "session-result.json").writeText(JSONObject().put("passed", passed && cleaned && released)
                .put("heldOwnerAReviewCount", 1).put("ownerBReviewCount", 0).put("fixtureCleanupSucceeded", cleaned).toString(2))
            try { saveEvidence() } finally { restoreSettings(original) }
            if (passed) check(cleaned && released) { "Acceptance fixture cleanup failed" }
        }
    }

    @Test fun actualRoundOneAddUndoAndLibraryRefresh() {
        prepare("round")
        val original = snapshotSettings()
        val reserve = fixture.getJSONArray("rounds").getJSONObject(0)
        val query = java.net.URLEncoder.encode(reserve.getString("reserveWord"), "UTF-8")
        var changed = false
        var passed = false
        try {
            login("a")
            val before = api("GET", "/home").getInt("flashcardCount")
            click("Lesson"); click("Round 1,", substring = true); startRound()
            // Round 1 starts at the first vocabulary, including cards already saved.
            // Keep those cards through the real idempotent C1 action; never skip a
            // reviewed card or reset its SRS to reach the one unreviewed reserve.
            repeat(10) {
                if (find(reserve.getString("reserveWord")) == null) {
                    await("Đã có")
                    click("Đã có")
                    SystemClock.sleep(650)
                }
            }
            await(reserve.getString("reserveWord"))
            changed = true
            click("Thêm vào Flashcard"); await("Đã thêm vào Flashcard")
            screenshot("round-one-added")
            click("Hoàn tác")
            awaitCondition { api("GET", "/flashcards?search=$query").getInt("total") == 0 }
            click("Thêm vào Flashcard"); await("Đã thêm vào Flashcard")
            click("Close round"); click("Thoát")
            click("Practice"); click("Flashcards")
            await("${before + 1} words"); await("1 word due today"); await(reserve.getString("reserveWord"))
            screenshot("round-added-word-in-real-library")
            api("POST", "/rounds/${reserve.getString("roundId")}/vocabulary-action", JSONObject()
                .put("vocabularyId", reserve.getString("reserveVocabularyId")).put("action", "skip"))
            changed = false
            click("Refresh"); await("You're all caught up!")
            screenshot("library-after-unreviewed-reserve-cleanup")
            click("Back"); await("You're all caught up!")
            screenshot("practice-after-round-fixture-cleanup")
            passed = true
        } finally {
            val cleaned = !changed || runCatching { api("POST", "/rounds/${reserve.getString("roundId")}/vocabulary-action",
                JSONObject().put("vocabularyId", reserve.getString("reserveVocabularyId")).put("action", "skip")) }.isSuccess
            File(evidence, "round-result.json").writeText(JSONObject().put("passed", passed && cleaned)
                .put("fixtureCleanupSucceeded", cleaned).toString(2))
            try { saveEvidence() } finally { restoreSettings(original) }
            if (passed) check(cleaned) { "Round acceptance fixture cleanup failed" }
        }
    }

    private fun control(path: String, method: String = "GET"): JSONObject {
        val proxy = Proxy(Proxy.Type.HTTP, InetSocketAddress("127.0.0.1", 18082))
        val connection = URL("http://127.0.0.1:8000/__acceptance/$path").openConnection(proxy) as HttpURLConnection
        connection.requestMethod = method; connection.connectTimeout = 10_000; connection.readTimeout = 10_000
        connection.setRequestProperty("Authorization", "Bearer " + fixture.getJSONObject("a").getString("token"))
        check(connection.responseCode == 200) { "Local acceptance control failed" }
        return connection.inputStream.bufferedReader().use { JSONObject(it.readText()) }
    }
    private fun logout() {
        click("Profile"); click("Đăng xuất"); await("Đăng xuất tài khoản?")
        click("Đăng xuất", last = true); await("ĐĂNG NHẬP")
    }
    private fun startRound() {
        awaitCondition { find("Bắt đầu") != null || find("Làm lại") != null }
        click(if (find("Bắt đầu") != null) "Bắt đầu" else "Làm lại")
    }
    private fun scrollToEnd() {
        repeat(5) {
            nodes(root()).firstOrNull { it.isScrollable && it.isVisibleToUser }
                ?.performAction(AccessibilityNodeInfo.ACTION_SCROLL_FORWARD)
            SystemClock.sleep(150)
        }
    }

    private fun login(alias: String) {
        step("Waiting for login UI for dedicated account $alias")
        await("ĐĂNG NHẬP")
        val fields = nodes(root()).filter { it.isEditable }.sortedBy { bounds(it).top }
        assertTrue(fields.size >= 2)
        setNodeText(fields[0], fixture.getJSONObject(alias).getString("identifier"))
        setNodeText(fields[1], fixture.getJSONObject(alias).getString("password"))
        click("ĐĂNG NHẬP"); await("Practice")
        step("Logged into Main")
    }
    private fun addReserve(reserve: JSONObject) = api("POST", "/rounds/${reserve.getString("roundId")}/vocabulary-action",
        JSONObject().put("vocabularyId", reserve.getString("reserveVocabularyId")).put("action", "flashcard"))
    private fun root(): AccessibilityNodeInfo? {
        val current = ui.rootInActiveWindow
        val all = nodes(current)
        if (all.any { it.text?.toString() == "System UI isn't responding" }) {
            step("System UI ANR overlay on this emulator; selected Wait")
            all.firstOrNull { it.text?.toString() == "Wait" }?.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            SystemClock.sleep(500)
            return ui.rootInActiveWindow
        }
        return current
    }
    private fun nodes(node: AccessibilityNodeInfo?): List<AccessibilityNodeInfo> = if (node == null) emptyList() else
        listOf(node) + (0 until node.childCount).flatMap { nodes(node.getChild(it)) }
    private fun bounds(node: AccessibilityNodeInfo) = Rect().also(node::getBoundsInScreen)
    private fun matches(node: AccessibilityNodeInfo, text: String, substring: Boolean): Boolean =
        listOfNotNull(node.text?.toString(), node.contentDescription?.toString()).any {
            it == text || it.split('\n').contains(text) || (substring && it.contains(text))
        }
    private fun find(text: String, substring: Boolean = false, selectable: Boolean = false, last: Boolean = false, actionable: Boolean = false): AccessibilityNodeInfo? {
        val found = nodes(root()).filter { it.isVisibleToUser && matches(it, text, substring) &&
            (!(selectable || actionable) || clickable(it) != null || (actionable && mainTabSelected(it, text))) }
        return if (last) found.lastOrNull() else found.firstOrNull()
    }
    private fun awaitCondition(test: () -> Boolean) {
        val end = SystemClock.elapsedRealtime() + 90_000
        do { if (test()) return; SystemClock.sleep(150) } while (SystemClock.elapsedRealtime() < end)
        throw AssertionError("Native UI condition timed out")
    }
    private fun awaitNode(text: String, selectable: Boolean = false): AccessibilityNodeInfo {
        awaitCondition { find(text, selectable = selectable) != null }
        return find(text, selectable = selectable) ?: error("Node disappeared")
    }
    private fun await(text: String) { awaitNode(text) }
    private fun clickable(node: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        var item: AccessibilityNodeInfo? = node
        repeat(4) { if (item?.isClickable == true) return item; item = item?.parent }
        return null
    }
    private fun selectedAncestor(node: AccessibilityNodeInfo): Boolean {
        var item: AccessibilityNodeInfo? = node
        repeat(4) { if (item?.isSelected == true) return true; item = item?.parent }
        return false
    }
    private fun mainTabSelected(node: AccessibilityNodeInfo, label: String) =
        label in setOf("Home", "Lesson", "Practice", "Profile") && selectedAncestor(node)
    private fun reveal(text: String, backwards: Boolean = false, substring: Boolean = false, selectable: Boolean = false, last: Boolean = false, actionable: Boolean = false): AccessibilityNodeInfo {
        repeat(35) {
            find(text, substring, selectable, last, actionable)?.let { return it }
            val scroller = nodes(root()).firstOrNull { it.isScrollable && it.isVisibleToUser }
            scroller?.performAction(if (backwards) AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD else AccessibilityNodeInfo.ACTION_SCROLL_FORWARD)
            SystemClock.sleep(250)
        }
        awaitCondition { find(text, substring, selectable, last, actionable) != null }
        return find(text, substring, selectable, last, actionable) ?: error("Node disappeared")
    }
    private fun click(text: String, backwards: Boolean = false, substring: Boolean = false, selectable: Boolean = false, last: Boolean = false) {
        step("Accessible click: $text")
        // Android exposes a selected Tab as selected rather than clickable. Selecting
        // that same tab again is already satisfied; do not search/scroll for an action.
        if (nodes(root()).any { it.isVisibleToUser && matches(it, text, substring) && mainTabSelected(it, text) }) return
        val node = reveal(text, backwards, substring, selectable, last, actionable = true)
        if (mainTabSelected(node, text)) return
        clickable(node) ?: error("UI node has no click action: $text")
        // Incoming navigation/loading can invalidate a previously obtained native node.
        // Re-resolve it; retry only when Android says no click action was dispatched.
        awaitCondition {
            val action = find(text, substring, selectable, last, actionable = true)?.let(::clickable)
            action?.isEnabled == true && action.performAction(AccessibilityNodeInfo.ACTION_CLICK)
        }
        SystemClock.sleep(250)
    }
    private fun setNodeText(node: AccessibilityNodeInfo, text: String) {
        check(node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, Bundle().apply {
            putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        }))
    }
    private fun setText(text: String) {
        val field = nodes(root()).first { it.isEditable }
        field.performAction(AccessibilityNodeInfo.ACTION_CLICK)
        setNodeText(field, text)
    }
    private fun treeText(node: AccessibilityNodeInfo?) = nodes(node).joinToString(" ") { "${it.text} ${it.contentDescription}" }
    /** Capture short real playback without racing a transient accessibility label. */
    private fun playPronunciation(word: String) {
        val manager = instrumentation.targetContext.getSystemService(AudioManager::class.java)
        fun List<AudioPlaybackConfiguration>.hasWordPlayback() = any {
            it.audioAttributes.usage == AudioAttributes.USAGE_MEDIA &&
                it.audioAttributes.contentType == AudioAttributes.CONTENT_TYPE_SPEECH
        }
        assertFalse("No word playback should already be active", manager.activePlaybackConfigurations.hasWordPlayback())
        val active = CountDownLatch(1)
        val events = AtomicInteger()
        val thread = HandlerThread("FlashcardPlaybackAudit").apply { start() }
        val callback = object : AudioManager.AudioPlaybackCallback() {
            override fun onPlaybackConfigChanged(configs: MutableList<AudioPlaybackConfiguration>) {
                if (configs.hasWordPlayback() && manager.activePlaybackConfigurations.hasWordPlayback()) {
                    events.incrementAndGet()
                    active.countDown()
                }
            }
        }
        manager.registerAudioPlaybackCallback(callback, Handler(thread.looper))
        var observed = false
        try {
            click("Play pronunciation for $word")
            observed = active.await(15, TimeUnit.SECONDS)
        } finally {
            manager.unregisterAudioPlaybackCallback(callback)
            thread.quitSafely()
            receipts.put(JSONObject().put("source", "Android AudioManager active playback")
                .put("word", word).put("usage", "MEDIA").put("contentType", "SPEECH")
                .put("observed", observed).put("callbacks", events.get()))
        }
        assertTrue("Expected active MEDIA/SPEECH playback after tapping the word speaker", observed)
    }

    private fun screenshot(name: String) {
        ui.takeScreenshot()?.let { image -> File(evidence, "$name.png").outputStream().use { image.compress(Bitmap.CompressFormat.PNG, 100, it) } }
    }
    private fun pressTileForScreenshot() {
        val tile = clickable(reveal("Flashcards", actionable = true)) ?: error("Flashcard tile missing")
        val rect = bounds(tile)
        val down = SystemClock.uptimeMillis()
        fun send(action: Int) {
            val event = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, rect.exactCenterX(), rect.exactCenterY(), 0)
            event.source = InputDevice.SOURCE_TOUCHSCREEN
            check(ui.injectInputEvent(event, true))
            event.recycle()
        }
        send(MotionEvent.ACTION_DOWN)
        try { SystemClock.sleep(120); screenshot("practice-pressed") }
        finally { send(MotionEvent.ACTION_CANCEL) }
        SystemClock.sleep(150)
        screenshot("practice-released")
    }
    private fun step(text: String) { File(evidence, "steps.log").appendText("${SystemClock.elapsedRealtime()} $text\n") }
    private fun shell(command: String) = ParcelFileDescriptor.AutoCloseInputStream(ui.executeShellCommand(command))
        .bufferedReader().use { it.readText() }
    private fun snapshotSettings(): Map<String, String> = listOf("system/font_scale", "system/accelerometer_rotation",
        "system/user_rotation", "global/animator_duration_scale", "global/http_proxy", "secure/enabled_accessibility_services",
        "secure/accessibility_enabled").associateWith { key -> shell("settings get ${key.replace('/', ' ')}").trim() }
    private fun restoreSettings(settings: Map<String, String>) {
        settings.forEach { (key, old) -> shell(if (old == "null") "settings delete ${key.replace('/', ' ')}" else "settings put ${key.replace('/', ' ')} $old") }
        shell("cmd uimode night no")
    }
    private fun saveEvidence() {
        File(evidence, "api-receipts.json").writeText(receipts.toString(2))
        File(evidence, "talkback-runtime.json").writeText(audits.toString(2))
        // Only the dedicated learning screens are captured; never capture login credentials.
        if (find("Search words...") != null || find("Flashcard Review") != null ||
            find("Keep learning, keep improving!") != null) screenshot("last-learning-screen")
    }

    private fun talkBack(name: String, labels: List<String>, forbidden: String? = null, accessibleClick: String? = null): Boolean {
        val manager = instrumentation.targetContext.getSystemService(AccessibilityManager::class.java)
        val service = manager.installedAccessibilityServiceList.firstOrNull { it.resolveInfo.serviceInfo.packageName == "com.google.android.marvin.talkback" }
        if (service == null) { audits.put(JSONObject().put("screen", name).put("available", false)); return false }
        val original = snapshotSettings()
        val component = ComponentName(service.resolveInfo.serviceInfo.packageName, service.resolveInfo.serviceInfo.name).flattenToString()
        val events = JSONArray()
        ui.setOnAccessibilityEventListener { event ->
            if (event.eventType == AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUSED) synchronized(events) {
                events.put(JSONObject().put("type", event.eventType).put("text", event.text.joinToString(" ")).put("description", event.contentDescription?.toString()))
            }
        }
        try {
            shell("settings put secure enabled_accessibility_services $component")
            shell("settings put secure accessibility_enabled 1"); SystemClock.sleep(1800)
            repeat(100) {
                if (manager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_SPOKEN).any {
                        it.resolveInfo.serviceInfo.packageName == "com.google.android.marvin.talkback" }) return@repeat
                SystemClock.sleep(150)
            }
            repeat(2) { if (root()?.packageName?.toString()?.startsWith("com.google.android.marvin.talkback") == true) { shell("input keyevent 4"); SystemClock.sleep(300) } }
            File(evidence, "talkback-$name-service.txt").writeText(shell("dumpsys accessibility"))
            val result = JSONObject().put("screen", name).put("available", true).put("spokenContentVerified", false)
                .put("enabledSpokenService", manager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_SPOKEN).any { it.resolveInfo.serviceInfo.packageName == "com.google.android.marvin.talkback" })
                .put("talkBackProcessRunning", shell("pidof ${service.resolveInfo.serviceInfo.processName}").trim().isNotEmpty())
            val found = JSONArray()
            labels.forEach { label ->
                val node = find(label, substring = true)
                val actionable = node?.let(::clickable)
                var focus = node
                repeat(3) { if (focus?.isFocusable != true && focus?.isScreenReaderFocusable != true) focus = focus?.parent }
                found.put(JSONObject().put("label", label).put("found", node != null).put("enabled", actionable?.isEnabled ?: node?.isEnabled)
                    .put("selected", actionable?.isSelected ?: node?.isSelected)
                    .put("focusAccepted", (focus ?: node)?.performAction(AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS)))
                SystemClock.sleep(800)
            }
            if (forbidden != null) assertFalse(treeText(root()).contains(forbidden))
            screenshot("talkback-$name")
            val clicked = accessibleClick?.let { label -> find(label)?.let(::clickable)?.performAction(AccessibilityNodeInfo.ACTION_CLICK) } == true
            result.put("nodes", found).put("events", events).put("accessibleClickAccepted", clicked)
            audits.put(result)
            return clicked
        } finally { ui.setOnAccessibilityEventListener(null); restoreSettings(original) }
    }

    private fun api(method: String, path: String, body: JSONObject? = null, account: String = "a"): JSONObject {
        val connection = URL(BuildConfig.BASE_URL.trimEnd('/') + path).openConnection() as HttpURLConnection
        connection.requestMethod = method; connection.connectTimeout = 15_000; connection.readTimeout = 30_000
        connection.setRequestProperty("Authorization", "Bearer " + fixture.getJSONObject(account).getString("token"))
        if (body != null) {
            connection.doOutput = true; connection.setRequestProperty("Content-Type", "application/json")
            connection.outputStream.use { it.write(body.toString().toByteArray()) }
        }
        val code = connection.responseCode
        receipts.put(JSONObject().put("method", method).put("path", path).put("http", code).put("traceId", connection.getHeaderField("X-Request-Id")))
        check(code in 200..299) { "$method $path returned HTTP $code" }
        return connection.inputStream.bufferedReader().use { JSONObject(it.readText()).getJSONObject("data") }
    }
}
