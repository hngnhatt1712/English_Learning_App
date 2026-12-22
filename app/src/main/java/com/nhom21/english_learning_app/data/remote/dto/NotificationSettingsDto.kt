package com.nhom21.english_learning_app.data.remote.dto

import kotlinx.serialization.Serializable

/** Full GET/PUT shape. Every field is required, including values matching server defaults. */
@Serializable
data class NotificationSettingsDto(
    val dailyReminderEnabled: Boolean,
    val reminderTime: String,
    val reviewReminderEnabled: Boolean,
)
