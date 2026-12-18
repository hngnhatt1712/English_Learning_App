package com.nhom21.english_learning_app.core.notifications

import com.google.firebase.messaging.FirebaseMessagingService
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import javax.inject.Inject

@AndroidEntryPoint
class OwlaMessagingService : FirebaseMessagingService() {
    @Inject lateinit var receiver: RegistrationTokenReceiver

    /** Firebase invokes onNewToken on its worker thread, not on the main/UI thread. */
    override fun onNewToken(token: String) {
        // Complete the durable write/enqueue before returning; no unowned launch that loses the callback.
        runBlocking(Dispatchers.IO) {
            receiver.onNewToken(token)
        }
    }
}
