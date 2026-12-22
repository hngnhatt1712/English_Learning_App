package com.nhom21.english_learning_app.core.notifications

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject

@HiltWorker
class DeviceRegistrationWorker @AssistedInject constructor(
    @Assisted context: Context,
    @Assisted parameters: WorkerParameters,
    private val sync: DeviceRegistrationSync
) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result {
        val request = inputData.getString(RegistrationScheduler.REQUEST_KEY) ?: return Result.failure()
        return when (sync.run(request)) {
            RegistrationOutcome.RETRY -> Result.retry()
            RegistrationOutcome.DONE, RegistrationOutcome.BLOCKED -> Result.success()
        }
    }
}
