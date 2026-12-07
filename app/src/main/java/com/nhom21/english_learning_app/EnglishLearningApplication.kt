package com.nhom21.english_learning_app

import android.app.Application
import dagger.hilt.android.HiltAndroidApp
import androidx.hilt.work.HiltWorkerFactory
import androidx.work.Configuration
import com.nhom21.english_learning_app.core.notifications.RegistrationScheduler
import javax.inject.Inject

/**
 * Application class annotated with [HiltAndroidApp] to enable
 * Hilt dependency injection throughout the app.
 */
@HiltAndroidApp
class EnglishLearningApplication : Application(), Configuration.Provider {
    @Inject lateinit var workerFactory: HiltWorkerFactory
    @Inject lateinit var registrationScheduler: RegistrationScheduler

    override val workManagerConfiguration: Configuration
        get() = Configuration.Builder().setWorkerFactory(workerFactory).build()

    override fun onCreate() {
        super.onCreate()
        registrationScheduler.start()
    }
}
