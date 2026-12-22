package com.nhom21.english_learning_app.core.notifications

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import com.nhom21.english_learning_app.core.network.TokenManager
import java.io.IOException
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import javax.inject.Inject

@AndroidEntryPoint
class OwlaMessagingService : FirebaseMessagingService() {
    @Inject lateinit var receiver: RegistrationTokenReceiver
    @Inject lateinit var tokens: TokenManager
    @Inject lateinit var notifications: NotificationSession

    override fun onMessageReceived(message: RemoteMessage) {
        // This app's contract accepts data-only messages.
        if (message.notification != null) return
        val payload = NotificationPayload.parse(message.data) ?: return
        try {
            // Firebase runs this callback off the UI thread. Finish the local check and post
            // before returning, with no network work in the callback.
            runBlocking {
                tokens.withCurrentSession(notificationSentAt = message.sentTime) { session ->
                    notifications.publish(payload, session.generation)
                }
            }
        } catch (_: IOException) {
            // A session that cannot be read cannot receive reminders.
        }
    }

    /** Firebase invokes onNewToken on its worker thread, not on the main/UI thread. */
    override fun onNewToken(token: String) {
        // Complete the durable write/enqueue before returning; no unowned launch that loses the callback.
        runBlocking(Dispatchers.IO) {
            receiver.onNewToken(token)
        }
    }
}
