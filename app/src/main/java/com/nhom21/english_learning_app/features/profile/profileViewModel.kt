package com.nhom21.english_learning_app.features.profile

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.transportFailure
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.data.remote.dto.ProfileDto
import com.nhom21.english_learning_app.data.remote.api.ProfileApi
import com.nhom21.english_learning_app.data.remote.dto.UpdateProfileRequest
import com.nhom21.english_learning_app.data.repository.AuthRepository
import com.nhom21.english_learning_app.data.repository.ChangePasswordResult
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.serialization.json.Json
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.IOException
import javax.inject.Inject
import kotlinx.serialization.SerializationException
import retrofit2.HttpException

/**
 * ViewModel quản lý dữ liệu và logic nghiệp vụ cho màn hình Profile (Hồ sơ).
 */
@HiltViewModel
class ProfileViewModel @Inject constructor(
    private val profileApi: ProfileApi,
    private val authRepository: AuthRepository,
    private val errors: ApiErrorParser = ApiErrorParser(Json { ignoreUnknownKeys = true }),
) : ViewModel() {

    private val _uiState = MutableStateFlow(ProfileUiState())
    val uiState: StateFlow<ProfileUiState> = _uiState.asStateFlow()
    private var profileLoad: Job? = null
    private var refreshPending = false
    private var hasResumed = false

    init {
        loadProfile()
    }

    fun onResume(isDirty: Boolean) {
        val refresh = hasResumed || isDirty
        hasResumed = true
        if (refresh) loadProfile(refreshAfterCurrent = isDirty)
    }

    fun loadProfile(refreshAfterCurrent: Boolean = false) {
        if (_uiState.value.isLoggingOut) return
        if (profileLoad?.isActive == true) {
            if (refreshAfterCurrent) refreshPending = true
            return
        }
        _uiState.update { it.copy(isLoading = true, errorMessage = null) }
        profileLoad = viewModelScope.launch {
            do {
                refreshPending = false
                val result = requestProfile { profileApi.getProfile() }
                ensureActive()
                if (!refreshPending) {
                    when (result) {
                        is ApiResult.Success -> _uiState.update { it.withProfile(result.data) }
                        is ApiResult.Failure -> _uiState.update {
                            it.copy(isLoading = false, errorMessage = profileError(result.error.type))
                        }
                    }
                }
            } while (refreshPending)
        }
    }

    fun dismissRefreshError() {
        _uiState.update { if (it.userId.isNotEmpty()) it.copy(errorMessage = null) else it }
    }

    private suspend fun requestProfile(call: suspend () -> ApiResponse<ProfileDto>): ApiResult<ProfileDto> {
        return try {
            val response = call()
            val data = response.data
            if (response.status && data != null) {
                ApiResult.Success(data)
            } else {
                ApiResult.Failure(ApiFailure(ApiErrorType.fromWire(response.error?.type), "Invalid profile response"))
            }
        } catch (error: HttpException) {
            ApiResult.Failure(errors.parse(error))
        } catch (error: IOException) {
            ApiResult.Failure(transportFailure(error))
        } catch (error: SerializationException) {
            ApiResult.Failure(transportFailure(error))
        }
    }

    private fun ProfileUiState.withProfile(data: ProfileDto) = copy(
        isLoading = false,
        userId = data.id,
        username = data.username,
        email = data.email,
        levelName = data.level?.name.orEmpty(),
        totalStars = data.totalStars,
        maxStars = data.maxStars,
        currentStreak = data.currentStreak,
        errorMessage = null,
    )

    private fun profileError(type: ApiErrorType) = when (type) {
        ApiErrorType.NETWORK -> "Không có kết nối. Kiểm tra mạng rồi thử lại."
        else -> "Không tải được hồ sơ. Thử lại sau."
    }

    // --- DIALOG SHOW / HIDE ---

    fun onOpenEditUsernameDialog() {
        _uiState.update {
            it.copy(
                showEditUsernameDialog = true,
                editUsernameInput = it.username,
                editUsernameError = null,
                editProfileError = null,
            )
        }
    }

    fun onCloseEditUsernameDialog() {
        _uiState.update {
            it.copy(
                showEditUsernameDialog = false, editUsernameInput = "",
                editUsernameError = null, editProfileError = null,
            )
        }
    }

    fun onOpenChangePasswordDialog() {
        _uiState.update {
            it.copy(
                showChangePasswordDialog = true,
                currentPasswordInput = "",
                newPasswordInput = "",
                confirmPasswordInput = "",
                currentPasswordError = null,
                newPasswordError = null,
                confirmPasswordError = null,
                passwordError = null
            )
        }
    }

    fun onCloseChangePasswordDialog() {
        if (_uiState.value.isSaving) return
        clearPasswordForm()
    }

    internal fun clearPasswordForm() {
        _uiState.update {
            it.copy(
                showChangePasswordDialog = false,
                currentPasswordInput = "",
                newPasswordInput = "",
                confirmPasswordInput = "",
                currentPasswordError = null,
                newPasswordError = null,
                confirmPasswordError = null,
                passwordError = null
            )
        }
    }

    fun onOpenLogoutDialog() {
        _uiState.update { it.copy(showLogoutDialog = true) }
    }

    fun onCloseLogoutDialog() {
        if (_uiState.value.isLoggingOut) return
        _uiState.update { it.copy(showLogoutDialog = false) }
    }

    fun onOpenContactUsSheet() {
        _uiState.update {
            it.copy(
                showContactUsSheet = true,
                contactMessageInput = "",
                contactMessageError = null
            )
        }
    }

    fun onCloseContactUsSheet() {
        _uiState.update { it.copy(showContactUsSheet = false, contactMessageError = null) }
    }

    fun onOpenThemeDialog() {
        _uiState.update { it.copy(showThemeDialog = true) }
    }

    fun onCloseThemeDialog() {
        _uiState.update { it.copy(showThemeDialog = false) }
    }

    // --- ACTIONS ---

    fun onUsernameInputChange(input: String) {
        _uiState.update {
            it.copy(editUsernameInput = input, editUsernameError = null, editProfileError = null)
        }
    }

    /**
     * Cập nhật username qua PUT /api/v1/profile
     */
    fun saveUsername(onUpdated: () -> Unit = {}) {
        val state = _uiState.value
        if (!state.canSaveUsername) return

        val newName = state.editUsernameInput.trim()
        _uiState.update { it.copy(isSaving = true, editUsernameError = null, editProfileError = null) }

        viewModelScope.launch {
            val result = requestProfile { profileApi.updateProfile(UpdateProfileRequest(username = newName)) }
            ensureActive()
            when (result) {
                is ApiResult.Success -> {
                    profileLoad?.cancel()
                    refreshPending = false
                    _uiState.update {
                        it.withProfile(result.data).copy(
                            isSaving = false,
                            showEditUsernameDialog = false,
                            snackbarMessage = "Đã cập nhật tên người dùng!"
                        )
                    }
                    onUpdated()
                }
                is ApiResult.Failure -> _uiState.update {
                    val failure = result.error
                    val usernameError = when {
                        failure.type == ApiErrorType.USERNAME_TAKEN -> "Tên người dùng đã được sử dụng."
                        failure.type == ApiErrorType.VALIDATION_ERROR &&
                            failure.fieldErrors.any { field -> field.field == "username" } ->
                            USERNAME_REQUIREMENTS
                        else -> null
                    }
                    val formError = when {
                        usernameError != null || failure.type == ApiErrorType.UNAUTHORIZED -> null
                        failure.type == ApiErrorType.NETWORK -> profileError(failure.type)
                        failure.type == ApiErrorType.VALIDATION_ERROR ->
                            "Thông tin chưa hợp lệ. Kiểm tra rồi thử lại."
                        else -> "Chưa lưu được thay đổi. Thử lại sau."
                    }
                    it.copy(isSaving = false, editUsernameError = usernameError, editProfileError = formError)
                }
            }
        }
    }

    fun onCurrentPasswordChange(v: String) {
        _uiState.update {
            it.copy(
                currentPasswordInput = v,
                currentPasswordError = null,
                passwordError = null
            )
        }
    }

    fun onNewPasswordChange(v: String) {
        _uiState.update {
            it.copy(
                newPasswordInput = v,
                newPasswordError = null,
                passwordError = null
            )
        }
    }

    fun onConfirmPasswordChange(v: String) {
        _uiState.update {
            it.copy(
                confirmPasswordInput = v,
                confirmPasswordError = null,
                passwordError = null
            )
        }
    }

    /**
     * Validates and submits password change request via [AuthRepository.changePassword].
     */
    fun submitChangePassword() {
        val state = _uiState.value
        if (state.isSaving || !state.showChangePasswordDialog) return

        val current = state.currentPasswordInput
        val newPass = state.newPasswordInput
        val confirm = state.confirmPasswordInput

        val curErr = PasswordPolicy.validateCurrentPassword(current)
        val newErr = PasswordPolicy.validateNewPassword(newPass)
        val confirmErr = PasswordPolicy.validateConfirmPassword(newPass, confirm)

        if (curErr != null || newErr != null || confirmErr != null) {
            _uiState.update {
                it.copy(
                    currentPasswordError = curErr,
                    newPasswordError = newErr,
                    confirmPasswordError = confirmErr,
                    passwordError = null
                )
            }
            return
        }

        _uiState.update {
            it.copy(
                isSaving = true,
                currentPasswordError = null,
                newPasswordError = null,
                confirmPasswordError = null,
                passwordError = null
            )
        }

        viewModelScope.launch {
            try {
                when (val result = authRepository.changePassword(current, newPass)) {
                    is ChangePasswordResult.Success -> {
                        _uiState.update {
                            it.copy(
                                showChangePasswordDialog = false,
                                currentPasswordInput = "",
                                newPasswordInput = "",
                                confirmPasswordInput = "",
                                currentPasswordError = null,
                                newPasswordError = null,
                                confirmPasswordError = null,
                                passwordError = null,
                                snackbarMessage = PasswordPolicy.MESSAGE_SUCCESS
                            )
                        }
                    }

                    is ChangePasswordResult.WrongCurrentPassword -> {
                        _uiState.update {
                            it.copy(
                                currentPasswordError = PasswordPolicy.ERROR_CURRENT_WRONG,
                                passwordError = null
                            )
                        }
                    }

                    is ChangePasswordResult.ValidationError -> {
                        var serverCurErr: String? = null
                        var serverNewErr: String? = null
                        var hasUnknownField = false

                        for ((field, code) in result.fieldErrors) {
                            when (field) {
                                "currentPassword" -> {
                                    if (serverCurErr == null) {
                                        serverCurErr = PasswordPolicy.mapCurrentPasswordCode(code)
                                    }
                                }
                                "newPassword" -> {
                                    if (serverNewErr == null) {
                                        serverNewErr = PasswordPolicy.mapNewPasswordCode(code)
                                    }
                                }
                                else -> {
                                    hasUnknownField = true
                                }
                            }
                        }

                        val generalErr = if (
                            serverCurErr == null &&
                            serverNewErr == null &&
                            (hasUnknownField || result.fieldErrors.isEmpty())
                        ) {
                            PasswordPolicy.ERROR_VALIDATION_GENERAL
                        } else {
                            null
                        }

                        _uiState.update {
                            it.copy(
                                currentPasswordError = serverCurErr,
                                newPasswordError = serverNewErr,
                                passwordError = generalErr
                            )
                        }
                    }

                    is ChangePasswordResult.SessionExpired -> {
                        // Global session expiration listener redirects to Login.
                    }

                    is ChangePasswordResult.NetworkError -> {
                        _uiState.update {
                            it.copy(passwordError = PasswordPolicy.ERROR_NETWORK)
                        }
                    }

                    is ChangePasswordResult.Unknown -> {
                        _uiState.update {
                            it.copy(passwordError = PasswordPolicy.ERROR_UNKNOWN)
                        }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                _uiState.update {
                    it.copy(passwordError = PasswordPolicy.ERROR_UNKNOWN)
                }
            } finally {
                _uiState.update { it.copy(isSaving = false) }
            }
        }
    }

    /** Logs out through the repository and navigates after local session cleanup. */
    fun logout(onLoggedOut: () -> Unit) {
        if (_uiState.value.isLoggingOut) return
        _uiState.update { it.copy(isLoggingOut = true) }
        profileLoad?.cancel()
        refreshPending = false
        viewModelScope.launch {
            try {
                authRepository.logout()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // The repository clears the local session before its best-effort server request.
            }
            ensureActive()
            _uiState.value = ProfileUiState()
            onLoggedOut()
        }
    }

    // --- TOGGLES ---

    fun toggleDailyReminder(enabled: Boolean) {
        _uiState.update { it.copy(dailyReminderEnabled = enabled) }
    }

    fun toggleReviewReminder(enabled: Boolean) {
        _uiState.update { it.copy(reviewReminderEnabled = enabled) }
    }

    fun toggleSound(enabled: Boolean) {
        _uiState.update { it.copy(soundEnabled = enabled) }
    }

    fun toggleVibrate(enabled: Boolean) {
        _uiState.update { it.copy(vibrateEnabled = enabled) }
    }

    fun selectAppTheme(mode: AppThemeMode) {
        _uiState.update { it.copy(appThemeMode = mode, showThemeDialog = false) }
    }

    fun onContactCategorySelect(cat: ContactCategory) {
        _uiState.update { it.copy(contactCategory = cat) }
    }

    fun onContactMessageChange(msg: String) {
        if (msg.length <= 1000) {
            _uiState.update { it.copy(contactMessageInput = msg, contactMessageError = null) }
        }
    }

    fun clearSnackbar() {
        _uiState.update { it.copy(snackbarMessage = null) }
    }
}
