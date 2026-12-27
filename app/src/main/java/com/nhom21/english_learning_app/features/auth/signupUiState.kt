package com.nhom21.english_learning_app.features.auth
import androidx.annotation.StringRes
import com.nhom21.english_learning_app.core.ui.UiError

/**
 * Immutable UI state for the Signup screen (D-C12).
 *
 * Preserves all existing fields (`username`, `email`, `password`, `confirmPassword`,
 * `isPasswordVisible`, `isConfirmPasswordVisible`, `isTermsAccepted`,
 * `isLoading`, `errorMessage`) and adds field-level and general error fields (`usernameError`,
 * `emailError`, `passwordError`, `confirmPasswordError`, `generalError`).
 * `generalError` and legacy `errorMessage` are kept synchronised by [SignupViewModel] so existing
 * UI composables and Previews continue to work without layout changes.
 */
data class SignUpUiState(
    val username: String = "",
    val email: String = "",
    val password: String = "",
    val confirmPassword: String = "",
    val isPasswordVisible: Boolean = false,
    val isConfirmPasswordVisible: Boolean = false,
    val isTermsAccepted: Boolean = false,
    val isLoading: Boolean = false,
    val retrySeconds: Long = 0,
    val responseError: UiError? = null,
    @StringRes
    val usernameError: Int? = null,
    @StringRes
    val emailError: Int? = null,
    @StringRes
    val passwordError: Int? = null,
    @StringRes
    val confirmPasswordError: Int? = null,
    @StringRes
    val generalError: Int? = null,
    @StringRes
    val errorMessage: Int? = null
)

/** Type alias matching the canonical `SignupUiState` naming in specification F.2 / D-C12. */
typealias SignupUiState = SignUpUiState
