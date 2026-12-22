package com.nhom21.english_learning_app.core.notifications

import android.content.Context
import androidx.work.*
import com.nhom21.english_learning_app.core.network.TokenManager
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.onEach
import kotlinx.coroutines.flow.retryWhen
import java.util.concurrent.TimeUnit
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class RegistrationScheduler @Inject constructor(
    @param:ApplicationContext private val context: Context,
    private val tokens: TokenManager
) : RegistrationWorkQueue {
    companion object { const val REQUEST_KEY = "registration_request" }
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    /** Application lifetime observer only schedules; WorkManager and DataStore own the durable work. */
    fun start() {
        scope.launch {
            tokens.registration.map { state ->
                if (state.session != null && (state.requestId == null ||
                        state.status == "synced" && state.notificationReadyAt == null)
                ) tokens.resumeRegistration()
                state.requestId?.takeIf { state.session != null && state.status == "pending" }
            }.distinctUntilChanged().onEach { request ->
                if (request != null) {
                    try {
                        enqueue(request)
                    } catch (_: Exception) {
                        // Queue/config failure: retain pending; next login/rotation/process start can try again.
                    }
                }
            }.retryWhen { cause, attempt ->
                if (cause is IOException && attempt < 3) { delay(30_000); true } else false
            }.catch {
                // Never surface raw persistence/config exceptions or crash a valid login.
            }.collect {}
        }
    }

    override fun enqueue(request: String) {
        val work = OneTimeWorkRequestBuilder<DeviceRegistrationWorker>()
            .setInputData(workDataOf(REQUEST_KEY to request)) // No JWT/token/user data in work input.
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .build()
        // Same request coalesces, fresh login/rotation has a fresh identity. Stale work is fenced before HTTP.
        WorkManager.getInstance(context).enqueueUniqueWork("fcm-registration-$request", ExistingWorkPolicy.KEEP, work)
            .result.get()
    }
}
