package com.nhom21.english_learning_app.core.notifications

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.remote.api.DeviceTokenRequest
import com.nhom21.english_learning_app.data.remote.api.NotificationsApi
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.*
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

enum class RegistrationOutcome { DONE, RETRY, BLOCKED }

@Singleton
class DeviceRegistrationSync @Inject constructor(
    private val tokens: TokenManager,
    private val provider: RegistrationTokenProvider,
    private val api: NotificationsApi,
    private val json: Json
) {
    /** Work input is an opaque request identity; read JWT/token freshly on every run. */
    suspend fun run(requestId: String): RegistrationOutcome = tokens.registrationMutex.withLock {
        var state = tokens.snapshot()
        if (state.session == null || state.requestId != requestId || state.status != "pending") {
            return@withLock RegistrationOutcome.DONE
        }
        if (!tokens.startRegistrationAttempt(state)) return@withLock RegistrationOutcome.BLOCKED
        try {
            // Bound each attempt including Firebase retrieval and HTTP. No main-thread blocking.
            withTimeout(20_000L) {
                if (state.fetchToken) {
                    val token = provider.currentToken()
                    if (!tokens.storeFetchedToken(state, token)) return@withTimeout RegistrationOutcome.DONE
                    state = tokens.snapshot()
                }
                val session = state.session ?: return@withTimeout RegistrationOutcome.DONE
                if (state.requestId != requestId || !tokens.isCurrent(session, requestId)) return@withTimeout RegistrationOutcome.DONE
                val token = state.token
                if (token.isNullOrBlank() || token.length > 4096) {
                    tokens.settle(state, "blocked")
                    return@withTimeout RegistrationOutcome.BLOCKED
                }
                val response = api.registerDeviceToken(
                    DeviceTokenRequest(token, "android"), SessionRequest(session, registrationRequestId = requestId)
                )
                response.errorBody()?.close()
                val raw = response.body()
                val complete = raw != null && raw.keys.containsAll(setOf("status", "message", "data", "error"))
                val body = if (complete) json.decodeFromJsonElement<ApiResponse<JsonElement>>(raw!!) else null
                when {
                    response.code() == 200 && body?.status == true && body.error == null &&
                        (body.data == null || body.data == JsonNull) -> {
                        tokens.settle(state, "synced")
                        RegistrationOutcome.DONE
                    }
                    response.code() == 429 || response.code() >= 500 -> RegistrationOutcome.RETRY
                    else -> {
                        // Shared interceptor handles current-session unauthorized; other 4xx/config stop this request.
                        tokens.settle(state, "blocked")
                        RegistrationOutcome.BLOCKED
                    }
                }
            }
        } catch (_: TimeoutCancellationException) {
            RegistrationOutcome.RETRY // Registration is idempotent; unlike notification SEND, retry is safe.
        } catch (e: CancellationException) {
            throw e
        } catch (_: IOException) {
            RegistrationOutcome.RETRY
        } catch (_: SerializationException) {
            tokens.settle(state, "blocked")
            RegistrationOutcome.BLOCKED
        } catch (_: IllegalArgumentException) {
            tokens.settle(state, "blocked")
            RegistrationOutcome.BLOCKED
        } catch (_: IllegalStateException) {
            tokens.settle(state, "blocked")
            RegistrationOutcome.BLOCKED
        } catch (_: Exception) {
            // Unknown SDK/config/input exceptions must not be logged raw or retried indefinitely.
            tokens.settle(state, "blocked")
            RegistrationOutcome.BLOCKED
        }
    }
}
