package com.nhom21.english_learning_app.core.network

import com.nhom21.english_learning_app.core.notifications.RegistrationTokenReceiver
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class TokenManagerTest {

    private lateinit var tokenManager: TokenManager

    @Before
    fun setUp() {
        val testDataStore = InMemoryPreferencesDataStore()
        tokenManager = TokenManager(testDataStore)
    }

    @Test
    fun saveToken_andReadOut_returnsCorrectToken() = runTest {
        tokenManager.saveToken("sample_jwt_token_123")
        val token = tokenManager.accessToken.first()
        assertEquals("sample_jwt_token_123", token)
    }

    @Test
    fun clearToken_andReadOut_returnsNull() = runTest {
        tokenManager.saveToken("sample_jwt_token_123")
        tokenManager.clearToken()
        val token = tokenManager.accessToken.first()
        assertNull(token)
    }

    @Test
    fun remindersAreFencedByRegistrationAndSessionGeneration() = runTest {
        tokenManager.saveToken("first-session")
        val previous = tokenManager.snapshot()
        var displayed: String? = null
        tokenManager.withCurrentSession(Long.MAX_VALUE) { displayed = it.generation }
        assertNull(displayed)

        tokenManager.settle(previous, "synced")
        val readyAt = requireNotNull(tokenManager.snapshot().notificationReadyAt)
        tokenManager.withCurrentSession(readyAt - 1) { displayed = it.generation }
        assertNull(displayed)
        tokenManager.withCurrentSession(readyAt) { displayed = it.generation }
        assertEquals(previous.session?.generation, displayed)

        assertTrue(tokenManager.clearIfCurrent(requireNotNull(previous.session)))
        tokenManager.saveToken("replacement-session")
        assertFalse(tokenManager.clearIfCurrent(requireNotNull(previous.session)))
        displayed = null
        tokenManager.withCurrentSession(readyAt) { displayed = it.generation }
        assertNull(displayed)
    }

    @Test
    fun tokenRotationStillEnqueuesTheCurrentSessionOnce() = runTest {
        tokenManager.saveToken("test-session")
        tokenManager.settle(tokenManager.snapshot(), "synced")
        val requests = mutableListOf<String>()
        val receiver = RegistrationTokenReceiver(tokenManager) { requests.add(it) }

        receiver.onNewToken("fixture-fcm-registration")
        val pending = tokenManager.snapshot()
        assertEquals("fixture-fcm-registration", pending.token)
        assertEquals("pending", pending.status)
        assertEquals(listOf(pending.requestId), requests)
    }

    @Test
    fun currentTokenBlocking_andClearTokenBlocking_workAsExpected() {
        tokenManager.clearTokenBlocking()
        assertNull(tokenManager.currentTokenBlocking())

        runTest {
            tokenManager.saveToken("blocking_jwt_token")
        }
        assertEquals("blocking_jwt_token", tokenManager.currentTokenBlocking())

        tokenManager.clearTokenBlocking()
        assertNull(tokenManager.currentTokenBlocking())
    }
}
