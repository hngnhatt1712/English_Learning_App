package com.nhom21.english_learning_app.core.notifications

enum class NotificationTarget(val uri: String) {
    HOME("englishlearning://home"),
    REVIEW("englishlearning://review");

    companion object {
        fun fromUri(uri: String?): NotificationTarget? = entries.firstOrNull { it.uri == uri }
    }
}

internal enum class ReminderType(
    val wireValue: String,
    val target: NotificationTarget,
    val channelId: String,
    val notificationId: Int
) {
    DAILY("daily_reminder", NotificationTarget.HOME, "daily_reminder", 101),
    REVIEW("review_due", NotificationTarget.REVIEW, "review_due", 102)
}

internal class NotificationPayload private constructor(
    val type: ReminderType,
    val title: String,
    val body: String
) {
    companion object {
        fun parse(data: Map<String, *>): NotificationPayload? {
            val type = ReminderType.entries.firstOrNull { it.wireValue == data["type"] } ?: return null
            if (NotificationTarget.fromUri(data["deepLink"] as? String) != type.target) return null
            val title = (data["title"] as? String)?.takeUnless(String::isBlank) ?: return null
            val body = (data["body"] as? String)?.takeUnless(String::isBlank) ?: return null
            return NotificationPayload(type, title, body)
        }
    }
}

internal fun canPostNotification(
    requiresPermission: Boolean,
    permissionGranted: Boolean,
    notificationsEnabled: Boolean
): Boolean = notificationsEnabled && (!requiresPermission || permissionGranted)
