package com.nhom21.english_learning_app.features.profile

import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.core.network.NetworkModule
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.remote.api.DeviceTokenRequest
import com.nhom21.english_learning_app.data.remote.api.NotificationsApi
import com.nhom21.english_learning_app.data.remote.dto.NotificationSettingsDto
import java.io.IOException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancel
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Response

@OptIn(ExperimentalCoroutinesApi::class)
class NotificationSettingsViewModelTest {
    private val dispatcher = StandardTestDispatcher()
    private val tokens = TokenManager(InMemoryPreferencesDataStore())
    private val api = FakeApi()
    private val json = NetworkModule.provideJson()
    private lateinit var model: NotificationSettingsViewModel

    @Before
    fun setup() {
        Dispatchers.setMain(dispatcher)
        model = NotificationSettingsViewModel(api, tokens, ApiErrorParser(json))
    }

    @After
    fun teardown() {
        model.viewModelScope.cancel()
        Dispatchers.resetMain()
    }

    @Test
    fun `initial defaults come from GET without saving`() = runTest(dispatcher) {
        assertEquals(NotificationSettingsState.Loading, model.state.value)
        tokens.saveToken("fixture")
        advanceUntilIdle()
        assertEquals(NotificationSettingsState.Ready(defaults), model.state.value)
        assertTrue(api.sent.isEmpty())
    }

    @Test
    fun `load failure has no fake settings and retry loads server values`() = runTest(dispatcher) {
        api.load = { throw IOException() }
        tokens.saveToken("fixture")
        advanceUntilIdle()
        assertTrue(model.state.value is NotificationSettingsState.Error)
        api.load = { defaults.copy(reminderTime = "08:55") }
        model.retry()
        assertEquals(NotificationSettingsState.Loading, model.state.value)
        advanceUntilIdle()
        assertEquals("08:55", ready().settings.reminderTime)
    }

    @Test
    fun `one toggle sends one complete update`() = runTest(dispatcher) {
        tokens.saveToken("fixture")
        advanceUntilIdle()
        model.setDaily(false)
        assertTrue(ready().saving)
        advanceUntilIdle()
        assertEquals(listOf(NotificationSettingsDto(false, "20:00", true)), api.sent)
        assertTrue(ready().saved)
    }

    @Test
    fun `updates arriving during PUT are coalesced and never run concurrently`() = runTest(dispatcher) {
        val first = CompletableDeferred<Unit>()
        api.save = { if (api.sent.size == 1) first.await(); it }
        tokens.saveToken("fixture")
        advanceUntilIdle()
        model.setDaily(false)
        advanceTimeBy(181)
        assertEquals(1, api.sent.size)
        model.setReview(false)
        model.setDaily(true)
        model.setTime(7, 5)
        assertEquals(NotificationSettingsDto(true, "07:05", false), ready().settings)
        assertEquals(1, api.sent.size)
        first.complete(Unit)
        advanceUntilIdle()
        assertEquals(1, api.maxInFlight)
        assertEquals(2, api.sent.size)
        assertEquals(ready().settings, api.sent.last())
    }

    @Test
    fun `failed PUT rolls back to last confirmed result`() = runTest(dispatcher) {
        tokens.saveToken("fixture")
        advanceUntilIdle()
        model.setTime(7, 5)
        advanceUntilIdle()
        api.save = { throw IOException() }
        model.setReview(false)
        advanceUntilIdle()
        assertEquals(defaults.copy(reminderTime = "07:05"), ready().settings)
        assertNotNull(ready().saveError)
        assertFalse(ready().saving)
    }

    @Test
    fun `old in-flight write cannot overwrite new session state`() = runTest(dispatcher) {
        val first = CompletableDeferred<Unit>()
        api.save = { first.await(); it }
        tokens.saveToken("fixture-a")
        advanceUntilIdle()
        model.setDaily(false)
        advanceTimeBy(181)
        api.load = { NotificationSettingsDto(true, "08:15", false) }
        tokens.saveToken("fixture-b")
        runCurrent()
        first.complete(Unit)
        advanceUntilIdle()
        assertEquals(NotificationSettingsDto(true, "08:15", false), ready().settings)
        assertFalse(ready().saving)
    }

    @Test
    fun `time change is disabled when both reminders are off`() = runTest(dispatcher) {
        api.load = { NotificationSettingsDto(false, "20:00", false) }
        tokens.saveToken("fixture")
        advanceUntilIdle()
        assertFalse(ready().settings.canSetReminderTime)
        model.setTime(7, 5)
        advanceUntilIdle()
        assertTrue(api.sent.isEmpty())
    }

    @Test
    fun `formatter pads 24-hour ASCII time`() {
        assertEquals(listOf("05:00", "00:05", "23:59"),
            listOf(formatReminderTime(5, 0), formatReminderTime(0, 5), formatReminderTime(23, 59)))
    }

    @Test
    fun `real app serializer includes all mandatory fields with default values`() {
        val body = json.parseToJsonElement(json.encodeToString(NotificationSettingsDto.serializer(), defaults)).jsonObject
        assertEquals(mapOf(
            "dailyReminderEnabled" to JsonPrimitive(true),
            "reminderTime" to JsonPrimitive("20:00"),
            "reviewReminderEnabled" to JsonPrimitive(true),
        ), body)
    }

    @Test
    fun `older Android skips runtime permission but checks settings`() {
        assertEquals(NotificationPermissionState.NotRequired, permission(runtime = false))
        assertEquals(NotificationPermissionState.BlockedInSystem, permission(runtime = false, app = false))
    }

    @Test
    fun `grant and channel block are independent`() {
        assertEquals(NotificationPermissionState.Granted, permission(granted = true))
        assertEquals(NotificationPermissionState.BlockedInSystem, permission(granted = true, channel = true))
    }

    @Test
    fun `stored prompt history distinguishes denial from first use`() {
        assertEquals(NotificationPermissionState.NeverAsked, permission())
        assertEquals(NotificationPermissionState.Denied, permission(asked = true, rationale = true))
        assertEquals(NotificationPermissionState.PermanentlyDenied, permission(asked = true))
    }

    @Test
    fun `opening screen never requests explanation without user intent`() {
        NotificationPermissionState.entries.forEach {
            assertFalse(shouldExplainNotificationPermission(false, it))
            assertEquals(it.canRequest, shouldExplainNotificationPermission(true, it))
        }
    }

    private fun permission(
        runtime: Boolean = true, granted: Boolean = false, asked: Boolean = false,
        rationale: Boolean = false, app: Boolean = true, channel: Boolean = false,
    ) = notificationPermissionState(runtime, granted, asked, rationale, app, channel)

    private fun ready() = model.state.value as NotificationSettingsState.Ready

    private class FakeApi : NotificationsApi {
        var load: suspend () -> NotificationSettingsDto = { defaults }
        var save: suspend (NotificationSettingsDto) -> NotificationSettingsDto = { it }
        val sent = mutableListOf<NotificationSettingsDto>()
        private var inFlight = 0
        var maxInFlight = 0
            private set

        override suspend fun getSettings(session: SessionRequest) = ApiResponse(true, "OK", load())

        override suspend fun updateSettings(
            settings: NotificationSettingsDto,
            session: SessionRequest,
        ): ApiResponse<NotificationSettingsDto> {
            sent += settings
            inFlight++
            maxInFlight = maxOf(maxInFlight, inFlight)
            try {
                return ApiResponse(true, "OK", save(settings))
            } finally {
                inFlight--
            }
        }

        override suspend fun registerDeviceToken(request: DeviceTokenRequest, session: SessionRequest): Response<JsonObject> =
            error("Not used")
    }

    private companion object {
        val defaults = NotificationSettingsDto(true, "20:00", true)
    }
}
