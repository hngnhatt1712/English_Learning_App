package com.nhom21.english_learning_app.features.profile

import com.nhom21.english_learning_app.R
import androidx.compose.ui.res.stringResource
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
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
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
import androidx.compose.ui.autofill.ContentType
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentType
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.text.input.ImeAction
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
    var confirmDiscard by remember { mutableStateOf(false) }
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
    LaunchedEffect(loaded) {
        if (loaded && !state.showEditUsernameDialog) viewModel.onOpenEditUsernameDialog()
    }
    val close = {
        viewModel.onCloseEditUsernameDialog()
        onBack()
    }
    val save = {
        keyboard?.hide()
        if (state.canSaveUsername) {
            focus.clearFocus()
            viewModel.saveUsername(onSaved)
        }
    }
    ProfileAccountForm(
        title = stringResource(R.string.profile_edit),
        saving = state.isSaving,
        error = state.editProfileError?.let { stringResource(it) },
        onBack = {
            if (state.hasUsernameChanges && state.showEditUsernameDialog) {
                keyboard?.hide()
                confirmDiscard = true
            } else close()
        },
        action = {
            Owla3DButton(
                text = stringResource(R.string.action_save),
                onClick = save,
                isLoading = state.isSaving,
                enabled = state.canSaveUsername,
                height = 56.dp,
                labelStyle = OwlaType.button,
            )
        },
    ) {
        if (!loaded) {
            Text(stringResource(state.errorMessage ?: R.string.profile_loading), style = OwlaType.body, color = roundColors().ink)
            if (state.errorMessage != null) {
                TextButton(onClick = { viewModel.loadProfile() }) { Text(stringResource(R.string.state_retry)) }
            }
        } else {
            val nameError = state.editUsernameError ?: USERNAME_REQUIREMENTS.takeIf {
                state.hasUsernameChanges && !isValidUsername(state.editUsernameInput)
            }
            OutlinedTextField(
                value = state.editUsernameInput,
                onValueChange = viewModel::onUsernameInputChange,
                modifier = Modifier.fillMaxWidth().semantics { contentType = ContentType.Username },
                label = { Text(stringResource(R.string.auth_username)) },
                singleLine = true,
                enabled = !state.isSaving && state.showEditUsernameDialog,
                isError = nameError != null,
                supportingText = { FieldFeedback(stringResource(nameError ?: USERNAME_REQUIREMENTS), nameError != null) },
                keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { save() }),
            )
            OutlinedTextField(
                value = state.email,
                onValueChange = {},
                modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.auth_email)) },
                enabled = false,
                readOnly = true,
                singleLine = true,
                supportingText = { Text(stringResource(R.string.profile_email_fixed)) },
                trailingIcon = { Icon(Icons.Default.Lock, contentDescription = null) },
            )
        }
    }
    if (confirmDiscard) {
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text(stringResource(R.string.profile_discard_title)) },
            text = { Text(stringResource(R.string.profile_discard_hint)) },
            confirmButton = { TextButton(onClick = close) { Text(stringResource(R.string.profile_discard)) } },
            dismissButton = {
                TextButton(onClick = { confirmDiscard = false }) { Text(stringResource(R.string.action_stay)) }
            },
        )
    }
}

@Composable
internal fun ChangePasswordScreen(viewModel: ProfileViewModel, onBack: () -> Unit) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val keyboard = LocalSoftwareKeyboardController.current
    val focus = LocalFocusManager.current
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
    val submit = {
        keyboard?.hide()
        if (state.canChangePassword) {
            focus.clearFocus()
            viewModel.submitChangePassword()
        }
    }
    ProfileAccountForm(
        title = stringResource(R.string.profile_password),
        saving = state.isSaving,
        error = state.passwordError?.let { stringResource(it) },
        onBack = onBack,
        action = {
            Owla3DButton(
                text = stringResource(R.string.profile_password),
                onClick = submit,
                isLoading = state.isSaving,
                enabled = state.canChangePassword,
                height = 56.dp,
                labelStyle = OwlaType.button,
            )
        },
    ) {
        ProfilePasswordField(
            stringResource(R.string.profile_current_password), state.currentPasswordInput, viewModel::onCurrentPasswordChange,
            state.currentPasswordError?.let { stringResource(it) }, enabled, ContentType.Password,
        )
        val newPasswordValid = PasswordPolicy.validateNewPassword(state.newPasswordInput) == null
        ProfilePasswordField(
            stringResource(R.string.auth_new_password), state.newPasswordInput, viewModel::onNewPasswordChange,
            state.newPasswordError?.let { stringResource(it) }, enabled, ContentType.NewPassword,
            hint = if (newPasswordValid) stringResource(R.string.profile_password_valid)
            else stringResource(R.string.profile_password_rules),
        )
        ProfilePasswordField(
            stringResource(R.string.profile_repeat_new_password), state.confirmPasswordInput, viewModel::onConfirmPasswordChange,
            (state.confirmPasswordError ?: PasswordPolicy.ERROR_CONFIRM_MISMATCH.takeIf { state.confirmPasswordInput.isNotEmpty() && state.confirmPasswordInput != state.newPasswordInput
            })?.let { stringResource(it) },
            enabled, ContentType.NewPassword, onDone = submit,
        )
    }
}

@Composable
private fun ProfileAccountForm(
    title: String,
    saving: Boolean,
    error: String?,
    onBack: () -> Unit,
    action: @Composable () -> Unit,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = roundColors()
    val snackbar = remember { SnackbarHostState() }
    LaunchedEffect(error) {
        snackbar.currentSnackbarData?.dismiss()
        if (error != null) snackbar.showSnackbar(error)
    }
    BackHandler { if (!saving) onBack() }
    Box(
        Modifier.fillMaxSize().background(colors.background).safeDrawingPadding().imePadding(),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(
            Modifier.widthIn(max = 600.dp).fillMaxSize().padding(horizontal = 16.dp),
        ) {
            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())
                    .padding(vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                TextButton(onClick = onBack, enabled = !saving) {
                    Text(stringResource(R.string.action_back), color = colors.accentInk)
                }
                Text(title, style = OwlaType.h1, color = colors.ink, modifier = Modifier.semantics { heading() })
                content()
            }
            SnackbarHost(snackbar)
            Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) { action() }
        }
    }
}

@Composable
private fun FieldFeedback(message: String, isError: Boolean) {
    Text(
        message,
        modifier = if (isError) Modifier.semantics { liveRegion = LiveRegionMode.Polite } else Modifier,
    )
}

@Composable
private fun ProfilePasswordField(
    label: String,
    value: String,
    onChange: (String) -> Unit,
    error: String?,
    enabled: Boolean,
    autofill: ContentType,
    hint: String? = null,
    onDone: (() -> Unit)? = null,
) {
    var visible by remember { mutableStateOf(false) }
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        modifier = Modifier.fillMaxWidth().semantics { contentType = autofill },
        label = { Text(label) },
        singleLine = true,
        enabled = enabled,
        isError = error != null,
        supportingText = (error ?: hint)?.let { message -> { FieldFeedback(message, error != null) } },
        keyboardOptions = KeyboardOptions(
            keyboardType = KeyboardType.Password,
            autoCorrectEnabled = false,
            imeAction = if (onDone == null) ImeAction.Next else ImeAction.Done,
        ),
        keyboardActions = if (onDone == null) KeyboardActions.Default else KeyboardActions(onDone = { onDone() }),
        visualTransformation = if (visible) VisualTransformation.None else PasswordVisualTransformation(),
        trailingIcon = {
            IconButton(onClick = { visible = !visible }, enabled = enabled) {
                Icon(
                    if (visible) Icons.Filled.VisibilityOff else Icons.Filled.Visibility,
                    contentDescription = stringResource(if (visible) R.string.auth_hide_field else R.string.auth_show_field, label.lowercase()),
                )
            }
        },
    )
}
