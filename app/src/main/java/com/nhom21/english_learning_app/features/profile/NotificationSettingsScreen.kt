package com.nhom21.english_learning_app.features.profile

import androidx.compose.ui.res.stringResource
import android.Manifest
import android.app.NotificationManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.app.ActivityCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.datastore.userDataStore
import com.nhom21.english_learning_app.core.notifications.ReminderType
import com.nhom21.english_learning_app.core.notifications.createReminderChannel
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import java.io.IOException
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

private val notificationAsked = booleanPreferencesKey("notification_permission_asked")

@Composable
internal fun NotificationSettingsScreen(
    onBack: () -> Unit,
    viewModel: NotificationSettingsViewModel = hiltViewModel(),
) {
    val context = LocalContext.current
    val activity = LocalActivity.current
    val scope = rememberCoroutineScope()
    val state by viewModel.state.collectAsStateWithLifecycle()
    val askedFlow = remember(context) {
        context.userDataStore.data.map { it[notificationAsked] == true }.catch { error ->
            if (error !is IOException) throw error
            emit(false)
        }
    }
    val asked by askedFlow.collectAsStateWithLifecycle(initialValue = null)
    var askedInMemory by rememberSaveable { mutableStateOf(false) }
    var showExplanation by rememberSaveable { mutableStateOf(false) }
    var showTime by rememberSaveable { mutableStateOf(false) }
    var snapshotVersion by remember { mutableStateOf(0) }
    val permission = remember(context, activity, asked, askedInMemory, snapshotVersion) {
        val requiresPermission = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
        val rationale = activity?.let {
            requiresPermission && ActivityCompat.shouldShowRequestPermissionRationale(it, Manifest.permission.POST_NOTIFICATIONS)
        } == true
        notificationPermissionState(
            requiresPermission = requiresPermission,
            granted = ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
                PackageManager.PERMISSION_GRANTED,
            asked = asked == true || askedInMemory,
            showsRationale = rationale,
            appEnabled = NotificationManagerCompat.from(context).areNotificationsEnabled(),
            channelBlocked = blockedReminderChannels(context).isNotEmpty(),
        )
    }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val deniedWithRationale = activity?.let {
            ActivityCompat.shouldShowRequestPermissionRationale(it, Manifest.permission.POST_NOTIFICATIONS)
        } == true
        // A dismissal on the first prompt leaves both grant and rationale unchanged.
        if (granted || deniedWithRationale || asked == true || askedInMemory) {
            askedInMemory = true
            scope.launch {
                try {
                    context.userDataStore.edit { it[notificationAsked] = true }
                } catch (_: IOException) {
                    // Keep the observed choice for the current screen when storage is unavailable.
                }
            }
        }
        snapshotVersion++
    }
    LifecycleResumeEffect(context) {
        ReminderType.entries.forEach { createReminderChannel(context, it) }
        snapshotVersion++
        onPauseOrDispose { }
    }

    val snackbar = remember { SnackbarHostState() }
    val ready = state as? NotificationSettingsState.Ready
    val saveError = ready?.saveError
    val saveErrorText = saveError?.let { stringResource(it) }
    LaunchedEffect(saveError, saveErrorText) {
        snackbar.currentSnackbarData?.dismiss()
        if (saveError != null && saveErrorText != null) {
            snackbar.showSnackbar(saveErrorText)
            viewModel.dismissSaveError(saveError)
        }
    }
    var showSaved by remember { mutableStateOf(false) }
    LaunchedEffect(ready?.saved, ready?.settings) {
        showSaved = ready?.saved == true
        if (showSaved) {
            delay(1500)
            showSaved = false
        }
    }

    val colors = roundColors()
    Box(Modifier.fillMaxSize().background(colors.background), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 600.dp).fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            TextButton(onClick = onBack) { Text(stringResource(R.string.action_back), color = colors.accentInk) }
            Text(stringResource(R.string.profile_notifications), color = colors.ink, style = OwlaType.h1, modifier = Modifier.semantics { heading() })
            when (val current = state) {
                NotificationSettingsState.Loading -> LoadingSkeleton(Modifier.fillMaxWidth(), shimmer = true) {
                    repeat(3) { SkeletonBlock(64.dp, Modifier.fillMaxWidth(), 16.dp) }
                }
                is NotificationSettingsState.Error -> ErrorState(
                    ErrorMapper.map(ApiErrorType.UNKNOWN), message = stringResource(current.message), onRetry = viewModel::retry,
                )
                is NotificationSettingsState.Ready -> {
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Image(painterResource(R.drawable.owla_head), null, Modifier.size(44.dp))
                        Text(stringResource(R.string.profile_reminders_intro), color = colors.ink, style = OwlaType.body)
                    }
                    val settings = current.settings
                    if (settings.canSetReminderTime && asked != null && !permission.allowsReminders) {
                        PermissionBanner(permission) {
                            if (shouldExplainNotificationPermission(true, permission)) showExplanation = true
                            else {
                                val channel = if (permission == NotificationPermissionState.BlockedInSystem &&
                                    NotificationManagerCompat.from(context).areNotificationsEnabled()
                                ) blockedReminderChannels(context).singleOrNull() else null
                                openNotificationSettings(context, channel)
                            }
                        }
                    }
                    Surface(shape = RoundedCornerShape(16.dp), color = colors.surface) {
                        Column {
                            ReminderSwitch(stringResource(R.string.notification_daily_channel), stringResource(R.string.profile_daily_reminder_hint), settings.dailyReminderEnabled) {
                                viewModel.setDaily(it)
                                if (asked != null && shouldExplainNotificationPermission(it, permission)) showExplanation = true
                            }
                            ReminderSwitch(stringResource(R.string.profile_review_reminder), stringResource(R.string.profile_review_reminder_hint), settings.reviewReminderEnabled) {
                                viewModel.setReview(it)
                                if (asked != null && shouldExplainNotificationPermission(it, permission)) showExplanation = true
                            }
                            Row(
                                Modifier.fillMaxWidth().heightIn(min = 56.dp)
                                    .clickable(enabled = settings.canSetReminderTime, role = Role.Button, onClickLabel = stringResource(R.string.profile_reminder_change_time)) { showTime = true }
                                    .semantics(mergeDescendants = true) { stateDescription = settings.reminderTime }
                                    .padding(16.dp),
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                val timeColor = if (settings.canSetReminderTime) colors.ink else MaterialTheme.colorScheme.onSurfaceVariant
                                Column(Modifier.weight(1f)) {
                                    Text(stringResource(R.string.profile_reminder_time), color = timeColor, style = OwlaType.body)
                                    Text(stringResource(R.string.profile_reminder_timezone), color = MaterialTheme.colorScheme.onSurfaceVariant, style = OwlaType.caption)
                                }
                                Text(settings.reminderTime, color = timeColor, style = OwlaType.h2)
                            }
                        }
                    }
                    Text(stringResource(R.string.profile_reminder_time_hint), color = MaterialTheme.colorScheme.onSurfaceVariant, style = OwlaType.caption)
                    val status = when {
                        current.saving -> stringResource(R.string.profile_saving)
                        showSaved -> stringResource(R.string.profile_saved)
                        else -> null
                    }
                    Box(Modifier.heightIn(min = 30.dp)) {
                        if (status != null) Text(status, color = colors.accentInk, style = OwlaType.caption,
                            modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                    }
                }
            }
        }
        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter))
    }

    if (showExplanation && ready != null && permission.canRequest) {
        AlertDialog(
            onDismissRequest = { showExplanation = false },
            icon = { Image(painterResource(R.drawable.ic_owla_ask), null, Modifier.size(72.dp)) },
            title = { Text(stringResource(R.string.profile_reminder_permission_title), style = OwlaType.h1) },
            text = { Text(stringResource(R.string.profile_reminder_permission_hint), style = OwlaType.body) },
            confirmButton = {
                Owla3DButton(
                    text = stringResource(R.string.profile_reminder_enable),
                    labelStyle = OwlaType.button,
                    height = 56.dp,
                    onClick = {
                        showExplanation = false
                        if (permission.canRequest && activity != null) launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
                    },
                )
            },
            dismissButton = { TextButton(onClick = { showExplanation = false }) { Text(stringResource(R.string.profile_reminder_later)) } },
        )
    }

    if (showTime && ready?.settings?.canSetReminderTime == true) {
        ReminderTimeDialog(
            value = ready.settings.reminderTime,
            onDismiss = { showTime = false },
            onConfirm = { hour, minute ->
                showTime = false
                viewModel.setTime(hour, minute)
            },
        )
    }
}

@Composable
private fun ReminderSwitch(title: String, description: String, checked: Boolean, change: (Boolean) -> Unit) {
    val colors = roundColors()
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp)
            .toggleable(checked, role = Role.Switch, onValueChange = change)
            .padding(16.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, color = colors.ink, style = OwlaType.body)
            Text(description, color = MaterialTheme.colorScheme.onSurfaceVariant, style = OwlaType.caption)
        }
        Switch(checked = checked, onCheckedChange = null)
    }
}

@Composable
private fun PermissionBanner(permission: NotificationPermissionState, action: () -> Unit) {
    val colors = roundColors()
    val message = when (permission) {
        NotificationPermissionState.BlockedInSystem -> stringResource(R.string.profile_reminder_blocked)
        NotificationPermissionState.PermanentlyDenied -> stringResource(R.string.profile_reminder_denied)
        else -> stringResource(R.string.profile_reminder_permission_needed)
    }
    Surface(shape = RoundedCornerShape(16.dp), color = colors.surface) {
        Column(Modifier.fillMaxWidth().padding(16.dp)) {
            Text(stringResource(R.string.profile_device_reminders), color = colors.ink, style = OwlaType.h2)
            Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant, style = OwlaType.body)
            TextButton(onClick = action) {
                Text(if (permission.canRequest) stringResource(R.string.profile_allow_notifications) else stringResource(R.string.profile_open_settings), color = colors.accentInk)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ReminderTimeDialog(value: String, onDismiss: () -> Unit, onConfirm: (Int, Int) -> Unit) {
    val picker = rememberTimePickerState(value.substring(0, 2).toInt(), value.substring(3).toInt(), is24Hour = true)
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(
            modifier = Modifier.padding(12.dp).widthIn(max = 440.dp).fillMaxWidth(),
            color = MaterialTheme.colorScheme.surface,
            shape = RoundedCornerShape(24.dp),
        ) {
            Column(
                Modifier.verticalScroll(rememberScrollState()).padding(12.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(stringResource(R.string.profile_reminder_time), style = OwlaType.h1)
                TimePicker(state = picker)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    TextButton(onDismiss) { Text(stringResource(R.string.action_cancel)) }
                    TextButton(onClick = { onConfirm(picker.hour, picker.minute) }) { Text(stringResource(R.string.action_confirm)) }
                }
            }
        }
    }
}

private fun blockedReminderChannels(context: Context): List<ReminderType> {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return emptyList()
    val manager = context.getSystemService(NotificationManager::class.java)
    return ReminderType.entries.filter {
        manager.getNotificationChannel(it.channelId)?.importance == NotificationManager.IMPORTANCE_NONE
    }
}

private fun openNotificationSettings(context: Context, channel: ReminderType?) {
    val fallback = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null))
    val intent = when {
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && channel != null ->
            Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                .putExtra(Settings.EXTRA_CHANNEL_ID, channel.channelId)
        Build.VERSION.SDK_INT >= Build.VERSION_CODES.O ->
            Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
        else -> fallback
    }
    try {
        context.startActivity(intent)
    } catch (_: ActivityNotFoundException) {
        context.startActivity(fallback)
    }
}
