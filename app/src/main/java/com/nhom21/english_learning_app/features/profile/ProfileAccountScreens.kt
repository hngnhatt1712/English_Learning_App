package com.nhom21.english_learning_app.features.profile

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import kotlinx.coroutines.flow.first

@Composable
internal fun EditProfileScreen(
    viewModel: ProfileViewModel,
    onBack: () -> Unit,
    onSaved: () -> Unit,
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val loaded = state.userId.isNotBlank()
    LaunchedEffect(loaded) {
        if (loaded && !state.showEditUsernameDialog) viewModel.onOpenEditUsernameDialog()
    }
    val close = {
        viewModel.onCloseEditUsernameDialog()
        onBack()
    }
    ProfileAccountForm("Chỉnh sửa hồ sơ", state.isSaving, close) {
        if (!loaded) {
            Text(state.errorMessage ?: "Đang tải hồ sơ", style = OwlaType.body, color = roundColors().ink)
            if (state.errorMessage != null) {
                TextButton(onClick = { viewModel.loadProfile() }) { Text("Thử lại") }
            }
        } else {
            OutlinedTextField(
                value = state.editUsernameInput,
                onValueChange = viewModel::onUsernameInputChange,
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Tên người dùng") },
                singleLine = true,
                enabled = !state.isSaving && state.showEditUsernameDialog,
                isError = state.editUsernameError != null,
                supportingText = state.editUsernameError?.let { failure -> { Text(failure) } },
            )
            OutlinedTextField(
                value = state.email,
                onValueChange = {},
                modifier = Modifier.fillMaxWidth(),
                label = { Text("Email") },
                readOnly = true,
                singleLine = true,
                trailingIcon = { Icon(Icons.Default.Lock, contentDescription = "Chỉ đọc") },
            )
            Owla3DButton(
                text = "Lưu thay đổi",
                onClick = { viewModel.saveUsername(onSaved) },
                isLoading = state.isSaving,
                enabled = !state.isSaving && state.showEditUsernameDialog,
            )
        }
    }
}

@Composable
internal fun ChangePasswordScreen(viewModel: ProfileViewModel, onBack: () -> Unit) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    DisposableEffect(viewModel) {
        onDispose { viewModel.clearPasswordForm() }
    }
    LaunchedEffect(viewModel) {
        viewModel.onOpenChangePasswordDialog()
        viewModel.uiState.first {
            !it.showChangePasswordDialog && !it.isSaving &&
                it.snackbarMessage == PasswordPolicy.MESSAGE_SUCCESS
        }
        onBack()
    }
    val enabled = !state.isSaving && state.showChangePasswordDialog
    ProfileAccountForm("Đổi mật khẩu", state.isSaving, onBack) {
        ProfilePasswordField(
            "Mật khẩu hiện tại", state.currentPasswordInput, viewModel::onCurrentPasswordChange,
            state.currentPasswordError, enabled,
        )
        ProfilePasswordField(
            "Mật khẩu mới", state.newPasswordInput, viewModel::onNewPasswordChange,
            state.newPasswordError, enabled,
        )
        ProfilePasswordField(
            "Nhập lại mật khẩu mới", state.confirmPasswordInput, viewModel::onConfirmPasswordChange,
            state.confirmPasswordError, enabled,
        )
        state.passwordError?.let {
            Text(it, style = OwlaType.body, color = MaterialTheme.colorScheme.error)
        }
        Owla3DButton(
            text = "Đổi mật khẩu",
            onClick = viewModel::submitChangePassword,
            isLoading = state.isSaving,
            enabled = enabled,
        )
    }
}

@Composable
private fun ProfileAccountForm(
    title: String,
    saving: Boolean,
    onBack: () -> Unit,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = roundColors()
    BackHandler { if (!saving) onBack() }
    Box(
        Modifier.fillMaxSize().background(colors.background).imePadding(),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(
            Modifier.widthIn(max = 600.dp).fillMaxSize()
                .verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            TextButton(onClick = onBack, enabled = !saving) {
                Text("Quay lại", color = colors.accentInk)
            }
            Text(title, style = OwlaType.h1, color = colors.ink, modifier = Modifier.semantics { heading() })
            content()
        }
    }
}

@Composable
private fun ProfilePasswordField(
    label: String,
    value: String,
    onChange: (String) -> Unit,
    error: String?,
    enabled: Boolean,
) {
    var visible by remember { mutableStateOf(false) }
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        modifier = Modifier.fillMaxWidth(),
        label = { Text(label) },
        singleLine = true,
        enabled = enabled,
        isError = error != null,
        supportingText = error?.let { failure -> { Text(failure) } },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
        visualTransformation = if (visible) VisualTransformation.None else PasswordVisualTransformation(),
        trailingIcon = {
            IconButton(onClick = { visible = !visible }, enabled = enabled) {
                Icon(
                    if (visible) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                    contentDescription = if (visible) "Ẩn $label" else "Hiện $label",
                )
            }
        },
    )
}
