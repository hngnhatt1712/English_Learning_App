package com.nhom21.english_learning_app.core.notifications

import dagger.Binds
import dagger.Module
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent

@Module
@InstallIn(SingletonComponent::class)
abstract class NotificationModule {
    @Binds abstract fun bindRegistrationTokenProvider(provider: FirebaseRegistrationTokenProvider): RegistrationTokenProvider
    @Binds abstract fun bindRegistrationWorkQueue(scheduler: RegistrationScheduler): RegistrationWorkQueue
}
