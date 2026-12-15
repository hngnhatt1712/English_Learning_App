package com.nhom21.english_learning_app.core.network

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import com.nhom21.english_learning_app.core.datastore.UserPreferences
import com.nhom21.english_learning_app.core.notifications.NotificationSession
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/** Credentials are deliberately excluded from toString and WorkManager input. */
class SessionSnapshot(val accessToken: String, val generation: String) {
    override fun toString() = "SessionSnapshot(redacted)"
}
class RegistrationState(
    val session: SessionSnapshot?, val token: String?, val requestId: String?,
    val fetchToken: Boolean, val status: String, val attempts: Int = 0,
    val notificationReadyAt: Long? = null
) {
    override fun toString() = "RegistrationState(redacted, status=$status)"
}
/** Pin background requests; logout may finish after local invalidation. */
class SessionRequest(
    val session: SessionSnapshot,
    val logout: Boolean = false,
    val registrationRequestId: String? = null
) {
    override fun toString() = "SessionRequest(redacted)"
}

@Singleton
class TokenManager private constructor(
    private val dataStore: DataStore<Preferences>,
    private val clearNotifications: () -> Unit
) {
    @Inject constructor(dataStore: DataStore<Preferences>, notifications: NotificationSession) :
        this(dataStore, notifications::clear)

    internal constructor(dataStore: DataStore<Preferences>) : this(dataStore, {})
    private companion object {
        val GENERATION = stringPreferencesKey("auth_generation")
        val FCM_TOKEN = stringPreferencesKey("fcm_registration_token")
        val REQUEST = stringPreferencesKey("fcm_sync_request")
        val FETCH = booleanPreferencesKey("fcm_fetch_token")
        val STATUS = stringPreferencesKey("fcm_sync_status")
        val ATTEMPTS = intPreferencesKey("fcm_sync_attempts")
        val NOTIFICATION_READY_AT = longPreferencesKey("fcm_notification_ready_at")
    }
    // Network serialization only; never hold a DataStore edit over network.
    val registrationMutex = Mutex()
    private val authStateMutex = Mutex()
    val accessToken: Flow<String?> = dataStore.data.map { it[UserPreferences.KEY_ACCESS_TOKEN] }
    val registration: Flow<RegistrationState> = dataStore.data.map(::state)
    private fun state(p: Preferences) = RegistrationState(
        p[UserPreferences.KEY_ACCESS_TOKEN]?.let { SessionSnapshot(it, p[GENERATION] ?: "legacy") },
        p[FCM_TOKEN], p[REQUEST], p[FETCH] ?: true, p[STATUS] ?: "pending", p[ATTEMPTS] ?: 0,
        p[NOTIFICATION_READY_AT]
    )
    suspend fun snapshot(): RegistrationState = registration.first()

    /** Every establishment, including identical JWTs, gets a new identity and sync. */
    suspend fun saveToken(token: String): Unit = authStateMutex.withLock {
        dataStore.edit {
            it.remove(NOTIFICATION_READY_AT)
            it[UserPreferences.KEY_ACCESS_TOKEN] = token
            it[GENERATION] = UUID.randomUUID().toString()
            it[REQUEST] = UUID.randomUUID().toString()
            it[FETCH] = true
            it[STATUS] = "pending"
            it[ATTEMPTS] = 0
        }
        clearNotifications()
    }
    suspend fun replaceTokenIfCurrent(session: SessionSnapshot, token: String): Boolean = authStateMutex.withLock {
        var replaced = false
        dataStore.edit {
            if (it[UserPreferences.KEY_ACCESS_TOKEN] == session.accessToken &&
                (it[GENERATION] ?: "legacy") == session.generation) {
                it.remove(NOTIFICATION_READY_AT)
                it[UserPreferences.KEY_ACCESS_TOKEN] = token
                it[GENERATION] = UUID.randomUUID().toString()
                it[REQUEST] = UUID.randomUUID().toString()
                it[FETCH] = true
                it[STATUS] = "pending"
                it[ATTEMPTS] = 0
                replaced = true
            }
        }
        if (replaced) clearNotifications()
        replaced
    }
    suspend fun resumeRegistration() {
        dataStore.edit {
            if (it[UserPreferences.KEY_ACCESS_TOKEN] == null) return@edit
            if (it[REQUEST] == null) {
                it[REQUEST] = UUID.randomUUID().toString()
                it[FETCH] = true
                it[STATUS] = "pending"
                it[ATTEMPTS] = 0
            } else if (it[STATUS] == "synced" && it[NOTIFICATION_READY_AT] == null) {
                // Existing AND-01 install with an already-synced device registration.
                it[NOTIFICATION_READY_AT] = System.currentTimeMillis()
            }
        }
    }
    suspend fun recordFcmToken(token: String) {
        require(token.isNotBlank() && token.length <= 4096)
        dataStore.edit {
            // Even a same-token callback supersedes any running fetch/request.
            it[FCM_TOKEN] = token
            it[REQUEST] = UUID.randomUUID().toString()
            it[FETCH] = false
            it[STATUS] = "pending"
            it[ATTEMPTS] = 0
        }
    }
    suspend fun storeFetchedToken(expected: RegistrationState, token: String): Boolean {
        require(token.isNotBlank() && token.length <= 4096)
        var changed = false
        dataStore.edit {
            if (matches(it, expected)) {
                it[FCM_TOKEN] = token
                it[FETCH] = false
                changed = true
            }
        }
        return changed
    }
    suspend fun settle(expected: RegistrationState, status: String) {
        require(status == "synced" || status == "blocked")
        dataStore.edit {
            if (matches(it, expected)) {
                it[STATUS] = status
                if (status == "synced" && it[NOTIFICATION_READY_AT] == null) {
                    it[NOTIFICATION_READY_AT] = System.currentTimeMillis()
                }
            }
        }
    }
    suspend fun startRegistrationAttempt(expected: RegistrationState): Boolean {
        var started = false
        dataStore.edit {
            if (matches(it, expected) && it[STATUS] == "pending") {
                val attempts = it[ATTEMPTS] ?: 0
                if (attempts < 5) {
                    it[ATTEMPTS] = attempts + 1
                    started = true
                } else it[STATUS] = "exhausted"
            }
        }
        return started
    }
    private fun matches(p: Preferences, expected: RegistrationState): Boolean =
        expected.session != null && p[UserPreferences.KEY_ACCESS_TOKEN] == expected.session.accessToken &&
            (p[GENERATION] ?: "legacy") == expected.session.generation && p[REQUEST] == expected.requestId
    suspend fun isCurrent(session: SessionSnapshot, registrationRequestId: String? = null): Boolean = snapshot().let {
        it.session?.generation == session.generation && it.session.accessToken == session.accessToken &&
            (registrationRequestId == null || (it.requestId == registrationRequestId && it.status == "pending"))
    }
    /** Serialize publishing/consuming a reminder with logout and session replacement. */
    internal suspend fun withCurrentSession(
        notificationSentAt: Long? = null,
        action: (SessionSnapshot) -> Unit
    ) = authStateMutex.withLock {
        val state = snapshot()
        val session = state.session ?: return@withLock
        if (notificationSentAt != null) {
            val readyAt = state.notificationReadyAt ?: return@withLock
            // Delayed messages queued for a former binding cannot be attributed to the new login.
            if (state.status != "synced" || notificationSentAt < readyAt) return@withLock
        }
        action(session)
    }

    /** Atomic compare-and-clear: late 401/logout cannot delete a replacement session. */
    suspend fun clearIfCurrent(session: SessionSnapshot, onCleared: () -> Unit = {}): Boolean = authStateMutex.withLock {
        var cleared = false
        dataStore.edit {
            if (it[UserPreferences.KEY_ACCESS_TOKEN] == session.accessToken &&
                (it[GENERATION] ?: "legacy") == session.generation) {
                it.remove(UserPreferences.KEY_ACCESS_TOKEN)
                it.remove(REQUEST)
                it.remove(NOTIFICATION_READY_AT)
                it[GENERATION] = UUID.randomUUID().toString()
                cleared = true
            }
        }
        // Publish expiration after durable clear and before another session can be established.
        if (cleared) {
            clearNotifications()
            onCleared()
        }
        cleared
    }
    suspend fun clearToken(): Unit = authStateMutex.withLock {
        dataStore.edit {
            it.remove(UserPreferences.KEY_ACCESS_TOKEN)
            it.remove(REQUEST)
            it.remove(NOTIFICATION_READY_AT)
            it[GENERATION] = UUID.randomUUID().toString()
        }
        clearNotifications()
    }
    // Only for background OkHttp/Firebase callback threads (D-A7), never UI.
    fun currentTokenBlocking(): String? = runBlocking { accessToken.first() }
    fun currentSessionBlocking(): SessionSnapshot? = runBlocking { snapshot().session }
    fun clearIfCurrentBlocking(session: SessionSnapshot, onCleared: () -> Unit = {}): Boolean =
        runBlocking { clearIfCurrent(session, onCleared) }
    fun isCurrentBlocking(session: SessionSnapshot, registrationRequestId: String? = null): Boolean =
        runBlocking { isCurrent(session, registrationRequestId) }
    fun clearTokenBlocking() = runBlocking { clearToken() }
}
