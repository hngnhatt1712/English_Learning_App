package com.nhom21.english_learning_app.features.profile

import android.content.res.Configuration
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.VolumeUp
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Vibration
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.navigation.ProfileAppearance
import com.nhom21.english_learning_app.core.navigation.ProfileChangePassword
import com.nhom21.english_learning_app.core.navigation.ProfileContact
import com.nhom21.english_learning_app.core.navigation.ProfileEdit
import com.nhom21.english_learning_app.core.navigation.ProfileNotifications
import com.nhom21.english_learning_app.core.navigation.Statistics
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.core.ui.components.StreakBadge
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

/**
 * Giao diện màn hình Hồ sơ cá nhân (ProfileScreen) bám sát Spec thiết kế Owla English (mục 8.15).
 */
@Composable
private fun ProfileScreen(
    uiState: ProfileUiState,
    onItemClick: (ProfileItem) -> Unit = {},
    onDismissRefreshError: () -> Unit = {},
    onSuccessMessageShown: () -> Unit = {},
    onRetryProfile: () -> Unit = {},
) {
    val colors = roundColors()
    val snackbarHostState = remember { SnackbarHostState() }
    val hasProfile = uiState.userId.isNotBlank()

    LaunchedEffect(uiState.errorMessage, hasProfile) {
        val message = uiState.errorMessage
        if (hasProfile && message != null) {
            val result = snackbarHostState.showSnackbar(
                message = message,
                actionLabel = "Thử lại",
                withDismissAction = true,
                duration = SnackbarDuration.Long,
            )
            onDismissRefreshError()
            if (result == SnackbarResult.ActionPerformed) onRetryProfile()
        }
    }

    LaunchedEffect(uiState.snackbarMessage) {
        uiState.snackbarMessage?.let {
            snackbarHostState.showSnackbar(it)
            onSuccessMessageShown()
        }
    }

    Scaffold(
        containerColor = colors.background,
        contentWindowInsets = WindowInsets(0),
        bottomBar = { SnackbarHost(snackbarHostState) },
    ) { innerPadding ->
        Box(Modifier.fillMaxSize().padding(innerPadding), contentAlignment = Alignment.TopCenter) {
            Column(
                Modifier.widthIn(max = 600.dp).fillMaxWidth()
                    .verticalScroll(rememberScrollState()).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Text(
                    "Hồ sơ cá nhân", style = OwlaType.h1, color = colors.ink,
                    modifier = Modifier.semantics { heading() },
                )
                when {
                    hasProfile -> ProfileHeaderCard(uiState)
                    uiState.errorMessage != null -> ProfileCard {
                        Column(Modifier.padding(16.dp)) {
                            Text(uiState.errorMessage, style = OwlaType.body, color = colors.ink)
                            TextButton(onClick = onRetryProfile, enabled = !uiState.isLoggingOut) {
                                Text("Thử lại", color = colors.accentInk)
                            }
                        }
                    }
                    else -> ProfileHeaderSkeleton()
                }
                ProfileOptionList(enabled = !uiState.isLoggingOut, onItemClick = onItemClick)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ProfileHeaderCard(uiState: ProfileUiState) {
    val colors = roundColors()
    ProfileCard {
        Column(
            Modifier.fillMaxWidth().padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Box(
                Modifier.size(96.dp).background(colors.background, CircleShape),
                contentAlignment = Alignment.Center,
            ) {
                OwlaMascot(OwlaExpression.Idle, Modifier.size(80.dp))
            }
            Text(
                uiState.username, style = OwlaType.h1, color = colors.ink,
                maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
            Row(
                horizontalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(Icons.Default.Lock, null, Modifier.size(16.dp), tint = colors.ink)
                Text(
                    uiState.email, Modifier.weight(1f, fill = false),
                    style = OwlaType.body, color = colors.ink,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
            }
            FlowRow(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                StreakBadge(streak = uiState.currentStreak, learnedToday = false)
                Surface(shape = CircleShape, color = colors.surface, border = BorderStroke(2.dp, colors.border)) {
                    Row(
                        Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            painterResource(R.drawable.ic_star), null,
                            Modifier.size(20.dp), tint = OwlaColors.SecondaryBase,
                        )
                        Text(
                            "${uiState.totalStars}/${uiState.maxStars} sao",
                            style = OwlaType.h2, color = colors.ink,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun ProfileHeaderSkeleton() {
    val border = roundColors().border
    ProfileCard {
        Column(
            Modifier.fillMaxWidth().padding(16.dp)
                .semantics { contentDescription = "Đang tải hồ sơ" },
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Box(Modifier.size(96.dp).background(border, CircleShape))
            Box(Modifier.width(144.dp).height(32.dp).background(border, CircleShape))
            Box(Modifier.width(184.dp).height(20.dp).background(border, CircleShape))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Box(Modifier.width(52.dp).height(36.dp).background(border, CircleShape))
                Box(Modifier.width(112.dp).height(36.dp).background(border, CircleShape))
            }
        }
    }
}

internal enum class ProfileItem(
    val title: String,
    val destination: Any?,
    val icon: Int? = null,
    val vector: ImageVector? = null,
) {
    StatisticsItem("Thống kê học tập", Statistics, R.drawable.ic_star),
    Edit("Chỉnh sửa hồ sơ", ProfileEdit, R.drawable.ic_name),
    Password("Đổi mật khẩu", ProfileChangePassword, R.drawable.ic_reset_password),
    Notifications("Thông báo", ProfileNotifications, vector = Icons.Filled.Notifications),
    Appearance("Giao diện", ProfileAppearance, vector = Icons.Filled.Settings),
    Sound("Âm thanh", ProfileAppearance, vector = Icons.AutoMirrored.Filled.VolumeUp),
    Vibration("Rung", ProfileAppearance, vector = Icons.Filled.Vibration),
    Contact("Liên hệ", ProfileContact, R.drawable.ic_profile),
    Logout("Đăng xuất", null, R.drawable.ic_logout),
}

internal val profileMenuGroups = listOf(
    "Học tập" to listOf(ProfileItem.StatisticsItem),
    "Tài khoản" to listOf(ProfileItem.Edit, ProfileItem.Password),
    "Ứng dụng" to listOf(ProfileItem.Notifications, ProfileItem.Appearance, ProfileItem.Sound, ProfileItem.Vibration),
    "Hỗ trợ" to listOf(ProfileItem.Contact),
)

@Composable
private fun ProfileCard(content: @Composable () -> Unit) {
    val colors = roundColors()
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = colors.surface,
        border = BorderStroke(2.dp, colors.border),
        content = content,
    )
}

@Composable
private fun ProfileOptionList(enabled: Boolean, onItemClick: (ProfileItem) -> Unit) {
    val colors = roundColors()
    profileMenuGroups.forEach { (title, items) ->
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(title, style = OwlaType.h2, color = colors.ink, modifier = Modifier.semantics { heading() })
            ProfileCard {
                Column {
                    items.forEachIndexed { index, item ->
                        if (index != 0) ProfileDivider(colors.border)
                        ProfileOptionRow(item, enabled) { onItemClick(item) }
                    }
                }
            }
        }
    }
    ProfileCard {
        ProfileOptionRow(ProfileItem.Logout, enabled) { onItemClick(ProfileItem.Logout) }
    }
}

@Composable
private fun ProfileOptionRow(item: ProfileItem, enabled: Boolean, onClick: () -> Unit) {
    val colors = roundColors()
    val ink = if (item == ProfileItem.Logout) MaterialTheme.colorScheme.error else colors.ink
    val iconTint = if (item == ProfileItem.Logout) ink else colors.accentInk
    Row(
        Modifier.fillMaxWidth().clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .heightIn(min = 48.dp).padding(horizontal = 16.dp, vertical = 12.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        item.icon?.let { Icon(painterResource(it), null, Modifier.size(24.dp), tint = iconTint) }
        item.vector?.let { Icon(it, null, Modifier.size(24.dp), tint = iconTint) }
        Text(item.title, Modifier.weight(1f), style = OwlaType.h2, color = ink)
        Icon(Icons.Default.ChevronRight, null, Modifier.size(20.dp), tint = iconTint)
    }
}

@Composable
private fun ProfileDivider(borderColor: Color) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(1.dp)
            .padding(horizontal = 18.dp)
            .background(borderColor.copy(alpha = 0.5f))
    )
}

// ---------------------------------------------------------------------------
// DIALOGS & BOTTOM SHEETS
// ---------------------------------------------------------------------------

@Composable
private fun LogoutDialog(
    isLoggingOut: Boolean,
    onConfirmLogout: () -> Unit,
    onDismissRequest: () -> Unit,
) {
    val colors = roundColors()
    AlertDialog(
        onDismissRequest = { if (!isLoggingOut) onDismissRequest() },
        containerColor = colors.surface,
        title = { Text("Đăng xuất tài khoản?", style = OwlaType.h2, color = colors.ink) },
        text = { Text("Bạn có thể đăng nhập lại để học tiếp.", style = OwlaType.body, color = colors.ink) },
        confirmButton = {
            Column(
                Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Owla3DButton(text = "Hủy", onClick = onDismissRequest, enabled = !isLoggingOut)
                TextButton(onClick = onConfirmLogout, enabled = !isLoggingOut) {
                    if (isLoggingOut) {
                        CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                    } else {
                        Text("Đăng xuất", color = MaterialTheme.colorScheme.error, style = OwlaType.button)
                    }
                }
            }
        },
    )
}

@Preview(name = "Profile Screen (Light)", showBackground = true, widthDp = 320, fontScale = 1.3f)
@Preview(name = "Profile Screen (Dark Mode)", showBackground = true, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ProfileScreenPreview() {
    ProfileScreen(ProfileUiState(userId = "preview", username = "OwlaEnglish", email = "owla@example.com"))
}

@Composable
internal fun ProfileRoute(
    viewModel: ProfileViewModel,
    onOpenDestination: (Any) -> Unit,
    onLoggedOut: () -> Unit,
) {
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()
    ProfileScreen(
        uiState = uiState,
        onItemClick = { item ->
            val destination = item.destination
            if (destination == null) viewModel.onOpenLogoutDialog()
            else onOpenDestination(destination)
        },
        onDismissRefreshError = viewModel::dismissRefreshError,
        onSuccessMessageShown = viewModel::clearSnackbar,
        onRetryProfile = { viewModel.loadProfile() },
    )
    if (uiState.showLogoutDialog) {
        LogoutDialog(
            isLoggingOut = uiState.isLoggingOut,
            onConfirmLogout = { viewModel.logout(onLoggedOut) },
            onDismissRequest = viewModel::onCloseLogoutDialog,
        )
    }
}

@Composable
internal fun ProfilePlaceholder(item: ProfileItem, onBack: () -> Unit) {
    val colors = roundColors()
    Box(Modifier.fillMaxSize().background(colors.background), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = 600.dp).fillMaxWidth()
                .verticalScroll(rememberScrollState()).padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(item.title, style = OwlaType.h1, color = colors.ink)
            OwlaMascot(OwlaExpression.Idle, Modifier.size(96.dp))
            Text("Sắp có", style = OwlaType.body, color = colors.ink)
            Owla3DButton(text = "Quay lại", onClick = onBack)
        }
    }
}
