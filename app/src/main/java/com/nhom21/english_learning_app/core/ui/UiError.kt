package com.nhom21.english_learning_app.core.ui

import androidx.annotation.StringRes
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.TransportIssue
import com.nhom21.english_learning_app.core.network.transportFailure
import kotlinx.coroutines.CancellationException

enum class UiErrorKind {
    CONNECTION, TIMEOUT, SECURE_CONNECTION, INVALID_RESPONSE, SERVER, SESSION,
    LOCKED, NOT_FOUND, FIELD, RATE_LIMITED, INCOMPLETE, GENERAL,
}

enum class UiErrorAction { RETRY, EDIT, SIGN_IN, BACK, RESUME }

data class UiError(
    val kind: UiErrorKind,
    @param:StringRes val message: Int,
    val action: UiErrorAction,
    val fieldMessages: Map<String, Int> = emptyMap(),
    val retryAfterSeconds: Long? = null,
    val traceId: String? = null,
) {
    val canRetry: Boolean get() = action == UiErrorAction.RETRY
}

object ErrorMapper {
    private const val DefaultRetryAfterSeconds = 30L
    private val requestId = Regex("[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")

    fun map(error: Throwable): UiError {
        if (error is CancellationException) throw error
        return map(transportFailure(error))
    }

    fun map(type: ApiErrorType): UiError = map(ApiFailure(type, ""))

    fun map(error: ApiFailure): UiError = when (error.type) {
        ApiErrorType.BAD_REQUEST -> general(R.string.state_error_bad_request)
        ApiErrorType.WRONG_PASSWORD -> field(R.string.state_error_wrong_password, "currentPassword")
        ApiErrorType.INVALID_OTP -> field(R.string.state_error_invalid_otp, "otp")
        ApiErrorType.INVALID_RESET_TOKEN -> field(R.string.state_error_invalid_reset)
        ApiErrorType.UNAUTHORIZED -> UiError(UiErrorKind.SESSION, R.string.state_error_session, UiErrorAction.SIGN_IN)
        ApiErrorType.INVALID_CREDENTIALS -> field(R.string.state_error_credentials)
        ApiErrorType.FORBIDDEN -> general(R.string.state_error_forbidden)
        ApiErrorType.LEVEL_LOCKED -> locked(R.string.state_error_level_locked)
        ApiErrorType.TOPIC_LOCKED -> locked(R.string.state_error_topic_locked)
        ApiErrorType.ROUND_LOCKED -> locked(R.string.state_error_round_locked)
        ApiErrorType.NOT_FOUND -> UiError(UiErrorKind.NOT_FOUND, R.string.state_error_missing, UiErrorAction.BACK)
        ApiErrorType.METHOD_NOT_ALLOWED -> general(R.string.state_error_general)
        ApiErrorType.EMAIL_TAKEN -> field(R.string.state_error_email_taken, "email")
        ApiErrorType.USERNAME_TAKEN -> field(R.string.state_error_username_taken, "username")
        ApiErrorType.ROUND_INCOMPLETE -> UiError(UiErrorKind.INCOMPLETE, R.string.state_error_incomplete, UiErrorAction.RESUME)
        ApiErrorType.PAYLOAD_TOO_LARGE -> field(R.string.state_error_too_large)
        ApiErrorType.VALIDATION_ERROR -> field(R.string.state_error_invalid_input).copy(
            fieldMessages = error.fieldErrors.associate { it.field to fieldMessage(it.code) },
        )
        ApiErrorType.RATE_LIMITED -> rateLimited(error)
        ApiErrorType.INTERNAL_ERROR -> server(error)
        ApiErrorType.NETWORK, ApiErrorType.UNKNOWN -> when {
            error.httpStatus == 429 -> rateLimited(error)
            (error.httpStatus ?: 0) in 500..599 -> server(error)
            error.httpStatus == 404 -> UiError(UiErrorKind.NOT_FOUND, R.string.state_error_missing, UiErrorAction.BACK)
            error.transportIssue == TransportIssue.TIMEOUT -> retry(UiErrorKind.TIMEOUT, R.string.state_error_timeout)
            error.transportIssue == TransportIssue.SECURE_CONNECTION ->
                retry(UiErrorKind.SECURE_CONNECTION, R.string.state_error_secure_connection)
            error.type == ApiErrorType.NETWORK -> retry(UiErrorKind.CONNECTION, R.string.state_error_connection)
            error.transportIssue == TransportIssue.INVALID_RESPONSE ->
                retry(UiErrorKind.INVALID_RESPONSE, R.string.state_error_invalid_response)
            else -> retry(UiErrorKind.GENERAL, R.string.state_error_general)
        }
    }

    @StringRes
    fun fieldMessage(code: String?): Int = when (code) {
        "REQUIRED" -> R.string.state_field_required
        "INVALID_FORMAT" -> R.string.state_field_format
        "MIN_LENGTH" -> R.string.state_field_min_length
        "MAX_LENGTH" -> R.string.state_field_max_length
        "MIN_VALUE" -> R.string.state_field_min_value
        "MAX_VALUE" -> R.string.state_field_max_value
        else -> R.string.state_field_invalid
    }

    private fun field(@StringRes message: Int, name: String? = null) = UiError(
        UiErrorKind.FIELD, message, UiErrorAction.EDIT,
        fieldMessages = if (name == null) emptyMap() else mapOf(name to message),
    )

    private fun retry(kind: UiErrorKind, @StringRes message: Int) = UiError(kind, message, UiErrorAction.RETRY)
    private fun locked(@StringRes message: Int) = UiError(UiErrorKind.LOCKED, message, UiErrorAction.BACK)
    private fun general(@StringRes message: Int) = UiError(UiErrorKind.GENERAL, message, UiErrorAction.BACK)

    private fun server(error: ApiFailure) = retry(UiErrorKind.SERVER, R.string.state_error_server).copy(
        traceId = error.traceId?.takeIf { requestId.matches(it) },
    )

    private fun rateLimited(error: ApiFailure) = retry(UiErrorKind.RATE_LIMITED, R.string.state_error_rate_limited).copy(
        retryAfterSeconds = error.retryAfterSeconds?.takeIf { it >= 0 } ?: DefaultRetryAfterSeconds,
    )
}
