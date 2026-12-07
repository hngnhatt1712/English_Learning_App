package com.nhom21.english_learning_app.core.notifications

import com.nhom21.english_learning_app.core.network.TokenManager
import javax.inject.Inject

fun interface RegistrationWorkQueue {
    fun enqueue(request: String)
}

/** Testable callback boundary: persist first, then enqueue only when authenticated. */
class RegistrationTokenReceiver @Inject constructor(
    private val tokens: TokenManager,
    private val queue: RegistrationWorkQueue
) {
    suspend fun onNewToken(token: String) {
        if (token.isBlank() || token.length > 4096) return
        tokens.recordFcmToken(token)
        val state = tokens.snapshot()
        if (state.session != null) {
            try {
                state.requestId?.let(queue::enqueue)
            } catch (_: Exception) {
                // Pending is durable; Application observer/restart can enqueue again.
            }
        }
    }
}
