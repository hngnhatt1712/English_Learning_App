package com.nhom21.english_learning_app.core.notifications

import com.google.firebase.messaging.FirebaseMessaging
import kotlinx.coroutines.suspendCancellableCoroutine
import javax.inject.Inject
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

fun interface RegistrationTokenProvider {
    suspend fun currentToken(): String
}

/** BoM 34.7.0 / Messaging 25.0.1: registration token API, never an installation ID. */
class FirebaseRegistrationTokenProvider @Inject constructor() : RegistrationTokenProvider {
    override suspend fun currentToken(): String = suspendCancellableCoroutine { continuation ->
        FirebaseMessaging.getInstance().token.addOnCompleteListener { task ->
            if (continuation.isActive) {
                if (task.isSuccessful) continuation.resume(task.result)
                else continuation.resumeWithException(task.exception ?: IllegalStateException("FCM token unavailable"))
            }
        }
    }
}
