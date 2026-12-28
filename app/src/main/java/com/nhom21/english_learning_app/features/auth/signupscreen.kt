package com.nhom21.english_learning_app.features.auth

import com.nhom21.english_learning_app.core.ui.retryWaitText
import android.content.res.Configuration
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Person
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.ui.res.stringResource
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.ui.theme.Baloo2
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.Quicksand
import com.nhom21.english_learning_app.ui.theme.roundColors

/**
 * Màn hình Đăng ký (SignUpScreen) của ứng dụng Owla English.
 * Thiết kế chuẩn UI/UX gamification với Mascot Owla, các ô nhập liệu bo tròn 20.dp,
 * phần chọn trình độ (A1, A2, B1), checkbox đồng ý điều khoản và nút 3D Đăng ký.
 */
@Composable
fun SignUpScreen(
    modifier: Modifier = Modifier,
    uiState: SignUpUiState = SignUpUiState(),
    onUsernameChange: (String) -> Unit = {},
    onEmailChange: (String) -> Unit = {},
    onPasswordChange: (String) -> Unit = {},
    onConfirmPasswordChange: (String) -> Unit = {},
    onTogglePasswordVisibility: () -> Unit = {},
    onToggleConfirmPasswordVisibility: () -> Unit = {},
    onTermsCheckedChange: (Boolean) -> Unit = {},
    onRegisterClick: () -> Unit = {},
    onLoginClick: () -> Unit = {}
) {
    val isDark = isOwlaDarkTheme()
    val focusManager = LocalFocusManager.current

    val backgroundColor = if (isDark) OwlaColors.DarkBackground else OwlaColors.LightBackground
    val surfaceColor = if (isDark) OwlaColors.DarkSurface else OwlaColors.LightSurface
    val textPrimary = if (isDark) OwlaColors.DarkTextPrimary else OwlaColors.LightTextPrimary
    val textSecondary = if (isDark) OwlaColors.DarkTextSecondary else OwlaColors.LightTextSecondary
    val borderColor = if (isDark) OwlaColors.DarkBorder else OwlaColors.LightBorder

    Surface(
        modifier = modifier.fillMaxSize(),
        color = backgroundColor
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 24.dp, vertical = 36.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center
        ) {
            // 1. Mascot Owla
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier.padding(bottom = 12.dp)
            ) {
                if (isDark) {
                    Box(
                        modifier = Modifier
                            .size(116.dp)
                            .clip(CircleShape)
                            .background(OwlaColors.PrimaryBase.copy(alpha = 0.12f))
                            .border(1.5.dp, OwlaColors.PrimaryBase.copy(alpha = 0.35f), CircleShape)
                    )
                }

                Image(
                    painter = painterResource(id = R.drawable.ic_owla),
                    contentDescription = stringResource(R.string.auth_mascot),
                    modifier = Modifier.size(100.dp)
                )
            }

            // 2. Tiêu đề
            var visible by remember { mutableStateOf(false) }
            LaunchedEffect(Unit) { visible = true }

            AnimatedVisibility(
                visible = visible,
                enter = fadeIn(tween(300)) + slideInVertically(tween(300)) { it / 6 }
            ) {
                Text(
                    text = stringResource(R.string.auth_signup_title),
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Bold,
                    fontFamily = Baloo2,
                    color = textPrimary,
                    textAlign = TextAlign.Center
                )
            }

            Spacer(modifier = Modifier.height(4.dp))

            Text(
                text = stringResource(R.string.auth_signup_intro),
                fontSize = 14.sp,
                fontWeight = FontWeight.Normal,
                fontFamily = Quicksand,
                color = textSecondary,
                textAlign = TextAlign.Center,
                lineHeight = 20.sp
            )

            Spacer(modifier = Modifier.height(24.dp))

            // 3. Ô nhập Tên đăng nhập
            OutlinedTextField(
                value = uiState.username,
                onValueChange = onUsernameChange,
                modifier = Modifier.fillMaxWidth(),
                placeholder = {
                    Text(
                        text = stringResource(R.string.auth_username),
                        fontFamily = Quicksand,
                        color = textSecondary,
                        fontSize = 15.sp
                    )
                },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Default.Person,
                        contentDescription = stringResource(R.string.auth_username),
                        tint = OwlaColors.PrimaryBase
                    )
                },
                singleLine = true,
                isError = uiState.usernameError != null,
                supportingText = if (uiState.usernameError != null) {
                    {
                        Text(
                            text = uiState.responseError?.fieldMessages?.get("username")?.let { stringResource(it) }
                                ?: stringResource(uiState.usernameError),
                            fontFamily = Quicksand,
                            fontSize = 12.sp,
                            color = roundColors().dangerInk
                        )
                    }
                } else null,
                enabled = !uiState.isLoading,
                shape = RoundedCornerShape(20.dp),
                colors = textFieldColors(surfaceColor, borderColor, textPrimary),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Text,
                    imeAction = ImeAction.Next
                )
            )

            Spacer(modifier = Modifier.height(14.dp))

            // 4. Ô nhập Email
            OutlinedTextField(
                value = uiState.email,
                onValueChange = onEmailChange,
                modifier = Modifier.fillMaxWidth(),
                placeholder = {
                    Text(
                        text = stringResource(R.string.auth_email),
                        fontFamily = Quicksand,
                        color = textSecondary,
                        fontSize = 15.sp
                    )
                },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Default.Email,
                        contentDescription = stringResource(R.string.auth_email),
                        tint = OwlaColors.PrimaryBase
                    )
                },
                singleLine = true,
                isError = uiState.emailError != null,
                supportingText = if (uiState.emailError != null) {
                    {
                        Text(
                            text = uiState.responseError?.fieldMessages?.get("email")?.let { stringResource(it) }
                                ?: stringResource(uiState.emailError),
                            fontFamily = Quicksand,
                            fontSize = 12.sp,
                            color = roundColors().dangerInk
                        )
                    }
                } else null,
                enabled = !uiState.isLoading,
                shape = RoundedCornerShape(20.dp),
                colors = textFieldColors(surfaceColor, borderColor, textPrimary),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Email,
                    imeAction = ImeAction.Next
                )
            )

            Spacer(modifier = Modifier.height(14.dp))

            // 5. Ô nhập Mật khẩu
            OutlinedTextField(
                value = uiState.password,
                onValueChange = onPasswordChange,
                modifier = Modifier.fillMaxWidth(),
                placeholder = {
                    Text(
                        text = stringResource(R.string.auth_password),
                        fontFamily = Quicksand,
                        color = textSecondary,
                        fontSize = 15.sp
                    )
                },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Default.Lock,
                        contentDescription = stringResource(R.string.auth_password),
                        tint = OwlaColors.PrimaryBase
                    )
                },
                trailingIcon = {
                    IconButton(onClick = onTogglePasswordVisibility) {
                        Icon(
                            painter = painterResource(
                                id = if (uiState.isPasswordVisible) R.drawable.ic_visibility else R.drawable.ic_visibility_off
                            ),
                            contentDescription = if (uiState.isPasswordVisible) stringResource(R.string.auth_hide_password) else stringResource(R.string.auth_show_password),
                            tint = if (uiState.isPasswordVisible) OwlaColors.PrimaryBase else textSecondary,
                            modifier = Modifier.size(22.dp)
                        )
                    }
                },
                singleLine = true,
                isError = uiState.passwordError != null,
                supportingText = if (uiState.passwordError != null) {
                    {
                        Text(
                            text = uiState.responseError?.fieldMessages?.get("password")?.let { stringResource(it) }
                                ?: stringResource(uiState.passwordError),
                            fontFamily = Quicksand,
                            fontSize = 12.sp,
                            color = roundColors().dangerInk
                        )
                    }
                } else null,
                enabled = !uiState.isLoading,
                visualTransformation = if (uiState.isPasswordVisible) VisualTransformation.None else PasswordVisualTransformation(),
                shape = RoundedCornerShape(20.dp),
                colors = textFieldColors(surfaceColor, borderColor, textPrimary),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Password,
                    imeAction = ImeAction.Next
                )
            )

            Spacer(modifier = Modifier.height(14.dp))

            // 6. Ô nhập Xác nhận mật khẩu
            OutlinedTextField(
                value = uiState.confirmPassword,
                onValueChange = onConfirmPasswordChange,
                modifier = Modifier.fillMaxWidth(),
                placeholder = {
                    Text(
                        text = stringResource(R.string.auth_confirm_password),
                        fontFamily = Quicksand,
                        color = textSecondary,
                        fontSize = 15.sp
                    )
                },
                leadingIcon = {
                    Icon(
                        imageVector = Icons.Default.Lock,
                        contentDescription = stringResource(R.string.auth_confirm_password),
                        tint = OwlaColors.PrimaryBase
                    )
                },
                trailingIcon = {
                    IconButton(onClick = onToggleConfirmPasswordVisibility) {
                        Icon(
                            painter = painterResource(
                                id = if (uiState.isConfirmPasswordVisible) R.drawable.ic_visibility else R.drawable.ic_visibility_off
                            ),
                            contentDescription = if (uiState.isConfirmPasswordVisible) stringResource(R.string.auth_hide_password) else stringResource(R.string.auth_show_password),
                            tint = if (uiState.isConfirmPasswordVisible) OwlaColors.PrimaryBase else textSecondary,
                            modifier = Modifier.size(22.dp)
                        )
                    }
                },
                singleLine = true,
                isError = uiState.confirmPasswordError != null,
                supportingText = if (uiState.confirmPasswordError != null) {
                    {
                        Text(
                            text = stringResource(uiState.confirmPasswordError),
                            fontFamily = Quicksand,
                            fontSize = 12.sp,
                            color = roundColors().dangerInk
                        )
                    }
                } else null,
                enabled = !uiState.isLoading,
                visualTransformation = if (uiState.isConfirmPasswordVisible) VisualTransformation.None else PasswordVisualTransformation(),
                shape = RoundedCornerShape(20.dp),
                colors = textFieldColors(surfaceColor, borderColor, textPrimary),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Password,
                    imeAction = ImeAction.Done
                ),
                keyboardActions = KeyboardActions(
                    onDone = { focusManager.clearFocus() }
                )
            )

            Spacer(modifier = Modifier.height(16.dp))

            // 7. Checkbox Đồng ý điều khoản
            Row(
                // The whole row is the control, so screen readers announce the terms with the checkbox.
                modifier = Modifier
                    .fillMaxWidth()
                    .toggleable(
                        value = uiState.isTermsAccepted,
                        role = Role.Checkbox,
                        onValueChange = onTermsCheckedChange
                    ),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Checkbox(
                    checked = uiState.isTermsAccepted,
                    onCheckedChange = null,
                    modifier = Modifier.size(48.dp),
                    colors = CheckboxDefaults.colors(
                        checkedColor = OwlaColors.AccentBase,
                        uncheckedColor = textSecondary
                    )
                )

                val terms = stringResource(R.string.auth_terms_of_use)
                val privacy = stringResource(R.string.auth_privacy_policy)
                val agreement = stringResource(R.string.auth_terms_text, terms, privacy)
                Text(
                    text = buildAnnotatedString {
                        append(agreement)
                        val emphasis = SpanStyle(color = OwlaColors.AccentBase, fontWeight = FontWeight.SemiBold)
                        for (phrase in listOf(terms, privacy)) {
                            val start = agreement.indexOf(phrase)
                            if (start >= 0) addStyle(emphasis, start, start + phrase.length)
                        }
                    },
                    fontSize = 13.sp,
                    fontFamily = Quicksand,
                    color = textSecondary,
                    modifier = Modifier.weight(1f)
                )
            }

            // 9. Thông báo lỗi
            val displayError = uiState.generalError?.let { original ->
                uiState.responseError?.let { stringResource(it.message) } ?: stringResource(original)
            } ?: uiState.errorMessage?.let { stringResource(it) }
            AnimatedVisibility(
                visible = displayError != null,
                enter = fadeIn(),
                exit = fadeOut()
            ) {
                if (displayError != null) {
                    Text(
                        text = displayError,
                        color = roundColors().dangerInk,
                        fontSize = 13.sp,
                        fontFamily = Quicksand,
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(top = 8.dp, start = 4.dp)
                    )
                }
            }

            Spacer(modifier = Modifier.height(20.dp))

            // 10. Nút Đăng ký 3D
            Owla3DButton(
                text = if (uiState.retrySeconds > 0L) retryWaitText(uiState.retrySeconds)
                    else stringResource(R.string.auth_signup_cta),
                onClick = {
                    focusManager.clearFocus()
                    onRegisterClick()
                },
                isLoading = uiState.isLoading,
                enabled = !uiState.isLoading && uiState.retrySeconds == 0L,
                baseColor = OwlaColors.PrimaryBase,
                shadowColor = OwlaColors.PrimaryShadow
            )

            Spacer(modifier = Modifier.height(10.dp))

            // 11. Footer: Đã có tài khoản? Đăng nhập
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center
            ) {
                Text(
                    text = stringResource(R.string.auth_signup_has_account) + " ",
                    fontSize = 15.sp,
                    fontFamily = Quicksand,
                    color = textSecondary
                )
                AuthLink(
                    text = stringResource(R.string.auth_login),
                    onClick = onLoginClick,
                    color = OwlaColors.AccentBase,
                    fontSize = 15.sp
                )
            }
        }
    }
}

@Composable
private fun textFieldColors(
    containerColor: Color,
    borderColor: Color,
    textPrimary: Color
) = OutlinedTextFieldDefaults.colors(
    focusedContainerColor = containerColor,
    unfocusedContainerColor = containerColor,
    disabledContainerColor = containerColor,
    focusedBorderColor = OwlaColors.PrimaryBase,
    unfocusedBorderColor = borderColor,
    focusedTextColor = textPrimary,
    unfocusedTextColor = textPrimary,
    cursorColor = OwlaColors.PrimaryBase
)

// ---------------------------------------------------------------------------
// PREVIEWS
// ---------------------------------------------------------------------------

@Preview(name = "1. Trạng thái rỗng (Default)", showBackground = true)
@Composable
fun SignUpScreenEmptyPreview() {
    var state by remember { mutableStateOf(SignUpUiState()) }

    SignUpScreen(
        uiState = state,
        onUsernameChange = { state = state.copy(username = it) },
        onEmailChange = { state = state.copy(email = it) },
        onPasswordChange = { state = state.copy(password = it) },
        onConfirmPasswordChange = { state = state.copy(confirmPassword = it) },
        onTogglePasswordVisibility = { state = state.copy(isPasswordVisible = !state.isPasswordVisible) },
        onToggleConfirmPasswordVisibility = { state = state.copy(isConfirmPasswordVisible = !state.isConfirmPasswordVisible) },
        onTermsCheckedChange = { state = state.copy(isTermsAccepted = it) }
    )
}

@Preview(name = "2. Trạng thái lỗi (Error)", showBackground = true)
@Composable
fun SignUpScreenErrorPreview() {
    SignUpScreen(
        uiState = SignUpUiState(
            username = "Nguyễn Văn A",
            email = "nguyenvana@owla.edu",
            password = "123",
            confirmPassword = "1234",
            isTermsAccepted = true,
            errorMessage = R.string.signup_error_confirm_mismatch
        )
    )
}

@Preview(name = "3. Trạng thái Loading", showBackground = true)
@Composable
fun SignUpScreenLoadingPreview() {
    SignUpScreen(
        uiState = SignUpUiState(
            username = "Trần Thị B",
            email = "tranthib@owla.edu",
            password = "securepassword",
            confirmPassword = "securepassword",
            isTermsAccepted = true,
            isLoading = true
        )
    )
}

@Preview(
    name = "4. Giao diện Dark Mode",
    showBackground = true,
    uiMode = Configuration.UI_MODE_NIGHT_YES
)
@Composable
fun SignUpScreenDarkModePreview() {
    Surface(color = OwlaColors.DarkBackground) {
        SignUpScreen(
            uiState = SignUpUiState(
                username = "Night Owl",
                email = "nightowl@owla.edu",
                isTermsAccepted = true
            )
        )
    }
}

/**
 * Stateful wrapper for [SignUpScreen] wired to [SignupViewModel] via Hilt (D-C8).
 * Collects [SignupViewModel.uiState] with [collectAsStateWithLifecycle] and one-shot
 * [SignupViewModel.events] in a [LaunchedEffect].
 */
@Composable
fun SignupRoute(
    modifier: Modifier = Modifier,
    viewModel: SignupViewModel = hiltViewModel(),
    onSignupSuccess: () -> Unit = {},
    onNavigateToLogin: () -> Unit = {}
) {
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()

    LaunchedEffect(Unit) {
        viewModel.events.collect { event ->
            when (event) {
                is SignupEvent.SignupSuccess -> onSignupSuccess()
                is SignupEvent.ShowMessage -> Unit
            }
        }
    }

    SignUpScreen(
        modifier = modifier,
        uiState = uiState,
        onUsernameChange = viewModel::onUsernameChange,
        onEmailChange = viewModel::onEmailChange,
        onPasswordChange = viewModel::onPasswordChange,
        onConfirmPasswordChange = viewModel::onConfirmPasswordChange,
        onTogglePasswordVisibility = viewModel::onTogglePasswordVisibility,
        onToggleConfirmPasswordVisibility = viewModel::onToggleConfirmPasswordVisibility,
        onTermsCheckedChange = viewModel::onTermsCheckedChange,
        onRegisterClick = viewModel::onSignupClick,
        onLoginClick = onNavigateToLogin
    )
}

/** Compatibility wrapper forwarding to [SignupRoute]. */
@Composable
fun SignUpRoute(
    modifier: Modifier = Modifier,
    viewModel: SignUpViewModel = hiltViewModel(),
    onSignupSuccess: () -> Unit = {},
    onNavigateToLogin: () -> Unit = {}
) {
    SignupRoute(
        modifier = modifier,
        viewModel = viewModel,
        onSignupSuccess = onSignupSuccess,
        onNavigateToLogin = onNavigateToLogin
    )
}
