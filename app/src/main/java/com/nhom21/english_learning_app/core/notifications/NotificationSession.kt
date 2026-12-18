package com.nhom21.english_learning_app.core.notifications

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.compose.ui.graphics.toArgb
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.graphics.drawable.toBitmap
import com.nhom21.english_learning_app.MainActivity
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class NotificationSession @Inject constructor(
    @param:ApplicationContext private val context: Context
) {
    val links = NotificationLinks()
    private val manager = NotificationManagerCompat.from(context)

    fun clear() {
        links.clear()
        manager.cancelAll()
    }

    internal fun publish(payload: NotificationPayload, generation: String) {
        val requiresPermission = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
        if (!canPostNotification(
                requiresPermission,
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
                    PackageManager.PERMISSION_GRANTED,
                manager.areNotificationsEnabled()
            )
        ) return
        val type = payload.type
        createChannel(type)
        val contentIntent = Intent(context, MainActivity::class.java)
            .setAction(ACTION_OPEN_NOTIFICATION)
            .setData(Uri.parse(type.target.uri))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra(EXTRA_GENERATION, generation)
        val pendingIntent = PendingIntent.getActivity(
            context,
            type.notificationId,
            contentIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_CANCEL_CURRENT or PendingIntent.FLAG_ONE_SHOT
        )
        val notification = NotificationCompat.Builder(context, type.channelId)
            .setSmallIcon(R.drawable.ic_owla_notification)
            .setColor((if (type == ReminderType.DAILY) OwlaColors.PrimaryBase else OwlaColors.ReviewAccent).toArgb())
            .setContentTitle(payload.title)
            .setContentText(payload.body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(payload.body))
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
        ContextCompat.getDrawable(context, R.drawable.owla_head)?.let {
            val size = (48 * context.resources.displayMetrics.density).toInt()
            notification.setLargeIcon(it.toBitmap(size, size))
        }
        try {
            manager.notify(type.notificationId, notification.build())
        } catch (_: SecurityException) {
            // The system can revoke the permission between the check and notify.
        }
    }

    private fun createChannel(type: ReminderType) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val (name, description) = when (type) {
            ReminderType.DAILY -> R.string.notification_daily_channel to R.string.notification_daily_description
            ReminderType.REVIEW -> R.string.notification_review_channel to R.string.notification_review_description
        }
        val channel = NotificationChannel(
            type.channelId,
            context.getString(name),
            NotificationManager.IMPORTANCE_DEFAULT
        ).apply { this.description = context.getString(description) }
        context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    companion object {
        private const val ACTION_OPEN_NOTIFICATION = "com.nhom21.english_learning_app.OPEN_NOTIFICATION"
        private const val EXTRA_GENERATION = "notification_generation"

        internal fun resolve(intent: Intent?): NotificationLink? {
            val target = NotificationTarget.fromUri(intent?.dataString) ?: return null
            return when (intent?.action) {
                Intent.ACTION_VIEW -> NotificationLink(target, generation = null)
                ACTION_OPEN_NOTIFICATION -> runCatching { intent.getStringExtra(EXTRA_GENERATION) }
                    .getOrNull()?.takeIf(String::isNotBlank)?.let { NotificationLink(target, it) }
                else -> null
            }
        }
    }
}
