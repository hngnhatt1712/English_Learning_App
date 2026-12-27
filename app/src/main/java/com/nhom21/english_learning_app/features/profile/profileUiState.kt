package com.nhom21.english_learning_app.features.profile

import com.nhom21.english_learning_app.R
import androidx.annotation.StringRes
import com.nhom21.english_learning_app.BuildConfig
import com.nhom21.english_learning_app.features.home.HomeTab

/**
 * Lựa chọn chế độ giao diện
 */
enum class AppThemeMode {
    SYSTEM,
    LIGHT,
    DARK
}

/**
 * Loại phản hồi khi gửi Liên hệ & Góp ý
 */
enum class ContactCategory(@StringRes val labelRes: Int) {
    FEEDBACK(R.string.profile_contact_feedback),
    BUG_REPORT(R.string.profile_contact_bug),
    OTHER(R.string.profile_contact_other)
}

internal val USERNAME_REQUIREMENTS = R.string.profile_username_requirements
private val usernamePattern = Regex("[A-Za-z0-9_.]{3,30}")

internal fun isValidUsername(input: String): Boolean = usernamePattern.matches(input.trim())

/**
 * UI State cho màn hình Profile (Hồ sơ cá nhân) của Owla English.
 * Tất cả số liệu hiển thị được lấy trực tiếp từ State và không hardcode/tự bịa.
 */
data class ProfileUiState(
    // Thông tin cá nhân (Header Card)
    val userId: String = "",
    val username: String = "",
    val email: String = "",
    val levelName: String = "",
    val totalStars: Int = 0,
    val maxStars: Int = 0,
    val currentStreak: Int = 0,
    val adminEmail: String = BuildConfig.ADMIN_EMAIL,

    // Thông tin phiên bản kỹ thuật
    val appVersionName: String = BuildConfig.VERSION_NAME,
    val appVersionCode: Int = BuildConfig.VERSION_CODE,

    // Cài đặt thông báo & hệ thống
    val dailyReminderEnabled: Boolean = true,
    val reminderTime: String = "20:00",
    val reviewReminderEnabled: Boolean = true,
    val soundEnabled: Boolean = true,
    val vibrateEnabled: Boolean = true,
    val appThemeMode: AppThemeMode = AppThemeMode.SYSTEM,

    // Trạng thái Dialog / BottomSheet
    val showEditUsernameDialog: Boolean = false,
    val showChangePasswordDialog: Boolean = false,
    val showLogoutDialog: Boolean = false,
    val showContactUsSheet: Boolean = false,
    val showThemeDialog: Boolean = false,

    // Form data & Validation
    val editUsernameInput: String = "",
    @StringRes
    val editUsernameError: Int? = null,
    @StringRes
    val editProfileError: Int? = null,

    val currentPasswordInput: String = "",
    val newPasswordInput: String = "",
    val confirmPasswordInput: String = "",
    @StringRes
    val currentPasswordError: Int? = null,
    @StringRes
    val newPasswordError: Int? = null,
    @StringRes
    val confirmPasswordError: Int? = null,
    @StringRes
    val passwordError: Int? = null,

    val contactCategory: ContactCategory = ContactCategory.FEEDBACK,
    val contactMessageInput: String = "",
    @StringRes
    val contactMessageError: Int? = null,

    // State điều khiển
    val selectedTab: HomeTab = HomeTab.PROFILE,
    val isLoading: Boolean = false,
    val isSaving: Boolean = false,
    val isLoggingOut: Boolean = false,
    @StringRes
    val snackbarMessage: Int? = null,
    @StringRes
    val errorMessage: Int? = null
) {
    val hasUsernameChanges: Boolean
        get() = editUsernameInput.trim() != username

    val canSaveUsername: Boolean
        get() = showEditUsernameDialog && !isSaving && hasUsernameChanges &&
            isValidUsername(editUsernameInput)

    val canChangePassword: Boolean
        get() = showChangePasswordDialog && !isSaving &&
            PasswordPolicy.validateCurrentPassword(currentPasswordInput) == null &&
            PasswordPolicy.validateNewPassword(newPasswordInput) == null &&
            PasswordPolicy.validateConfirmPassword(newPasswordInput, confirmPasswordInput) == null

    val currentPassword: String
        get() = currentPasswordInput

    val newPassword: String
        get() = newPasswordInput

    val confirmPassword: String
        get() = confirmPasswordInput

    override fun toString(): String {
        return "ProfileUiState(userId=$userId, username=$username, email=REDACTED, " +
            "showChangePasswordDialog=$showChangePasswordDialog, " +
            "currentPassword=REDACTED, newPassword=REDACTED, confirmPassword=REDACTED, " +
            "currentPasswordError=$currentPasswordError, newPasswordError=$newPasswordError, " +
            "confirmPasswordError=$confirmPasswordError, passwordError=$passwordError, " +
            "isSaving=$isSaving, isLoggingOut=$isLoggingOut)"
    }
}
