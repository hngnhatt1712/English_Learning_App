package com.nhom21.english_learning_app.features.profile

import com.nhom21.english_learning_app.R

/**
 * Pure password validation policy aligned with api-contract section 4.4 and backend schema rules.
 *
 * - Measures length in Unicode code points via [String.codePointCount] to match Python/Pydantic.
 * - Requires 8..64 code points, at least one ASCII letter (`A-Za-z`), and at least one ASCII digit (`0-9`).
 * - Never trims or normalizes whitespace/Unicode characters.
 */
object PasswordPolicy {

    const val MIN_CODE_POINTS = 8
    const val MAX_CODE_POINTS = 64

    val ERROR_CURRENT_REQUIRED = R.string.password_current_required
    val ERROR_CURRENT_TOO_LONG = R.string.password_current_too_long
    val ERROR_CURRENT_INVALID = R.string.password_current_invalid
    val ERROR_CURRENT_WRONG = R.string.state_error_wrong_password

    val ERROR_NEW_REQUIRED = R.string.password_new_required
    val ERROR_NEW_TOO_SHORT = R.string.password_new_short
    val ERROR_NEW_TOO_LONG = R.string.password_new_long
    val ERROR_NEW_COMPLEXITY = R.string.signup_error_password_complexity
    val ERROR_NEW_FORMAT_OR_SAME = R.string.signup_error_password_complexity
    val ERROR_NEW_INVALID = R.string.password_new_invalid

    val ERROR_CONFIRM_MISMATCH = R.string.signup_error_confirm_mismatch

    val ERROR_VALIDATION_GENERAL = R.string.state_error_invalid_input
    val ERROR_NETWORK = R.string.state_error_connection
    val ERROR_UNKNOWN = R.string.state_error_general
    val MESSAGE_SUCCESS = R.string.password_changed

    /**
     * Counts the number of Unicode code points in [value] without trimming or normalizing.
     */
    fun codePointLength(value: String): Int = value.codePointCount(0, value.length)

    /**
     * Validates the current password field on the client side.
     * Only rejects empty strings; maximum length is delegated to the backend.
     */
    fun validateCurrentPassword(value: String): Int? {
        if (value.isEmpty()) {
            return ERROR_CURRENT_REQUIRED
        }
        return null
    }

    /**
     * Validates the new password field according to contract section 4.4 (8..64 Unicode code points,
     * at least one ASCII letter and one ASCII digit, without trimming).
     */
    fun validateNewPassword(value: String): Int? {
        val cpCount = codePointLength(value)
        if (cpCount == 0) {
            return ERROR_NEW_REQUIRED
        }
        if (cpCount < MIN_CODE_POINTS) {
            return ERROR_NEW_TOO_SHORT
        }
        if (cpCount > MAX_CODE_POINTS) {
            return ERROR_NEW_TOO_LONG
        }

        var hasAsciiLetter = false
        var hasAsciiDigit = false
        var index = 0
        while (index < value.length) {
            val cp = value.codePointAt(index)
            if ((cp in 'A'.code..'Z'.code) || (cp in 'a'.code..'z'.code)) {
                hasAsciiLetter = true
            } else if (cp in '0'.code..'9'.code) {
                hasAsciiDigit = true
            }
            index += Character.charCount(cp)
        }

        if (!hasAsciiLetter || !hasAsciiDigit) {
            return ERROR_NEW_COMPLEXITY
        }
        return null
    }

    /**
     * Validates that the confirmation password matches the new password verbatim.
     */
    fun validateConfirmPassword(newPassword: String, confirmPassword: String): Int? {
        if (confirmPassword != newPassword) {
            return ERROR_CONFIRM_MISMATCH
        }
        return null
    }

    /**
     * Maps server validation error code for `currentPassword` into a localized message resource.
     */
    fun mapCurrentPasswordCode(code: String): Int {
        return when (code) {
            "REQUIRED", "MIN_LENGTH" -> ERROR_CURRENT_REQUIRED
            "MAX_LENGTH" -> ERROR_CURRENT_TOO_LONG
            else -> ERROR_CURRENT_INVALID
        }
    }

    /**
     * Maps server validation error code for `newPassword` into a localized message resource.
     */
    fun mapNewPasswordCode(code: String): Int {
        return when (code) {
            "REQUIRED" -> ERROR_NEW_REQUIRED
            "MIN_LENGTH" -> ERROR_NEW_TOO_SHORT
            "MAX_LENGTH" -> ERROR_NEW_TOO_LONG
            "INVALID_FORMAT" -> ERROR_NEW_FORMAT_OR_SAME
            else -> ERROR_NEW_INVALID
        }
    }
}
