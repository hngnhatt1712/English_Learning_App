package com.nhom21.english_learning_app.features.profile

internal enum class NotificationPermissionState {
    NotRequired, Granted, NeverAsked, Denied, PermanentlyDenied, BlockedInSystem;

    val canRequest: Boolean get() = this == NeverAsked || this == Denied
    val allowsReminders: Boolean get() = this == NotRequired || this == Granted
}

internal fun notificationPermissionState(
    requiresPermission: Boolean,
    granted: Boolean,
    asked: Boolean,
    showsRationale: Boolean,
    appEnabled: Boolean,
    channelBlocked: Boolean,
): NotificationPermissionState = when {
    requiresPermission && !granted -> when {
        showsRationale -> NotificationPermissionState.Denied
        asked -> NotificationPermissionState.PermanentlyDenied
        else -> NotificationPermissionState.NeverAsked
    }
    !appEnabled || channelBlocked -> NotificationPermissionState.BlockedInSystem
    requiresPermission -> NotificationPermissionState.Granted
    else -> NotificationPermissionState.NotRequired
}

internal fun shouldExplainNotificationPermission(
    userRequested: Boolean,
    permission: NotificationPermissionState,
): Boolean = userRequested && permission.canRequest
