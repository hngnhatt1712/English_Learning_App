package com.nhom21.english_learning_app.core.ui

import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.FieldError
import com.nhom21.english_learning_app.core.network.TransportIssue
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.SerializationException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import javax.net.ssl.SSLHandshakeException

class ErrorMapperTest {
    @Test fun everyContractErrorHasAnExplicitPresentation() {
        val cases = mapOf(
            ApiErrorType.BAD_REQUEST to (UiErrorKind.GENERAL to R.string.state_error_bad_request),
            ApiErrorType.WRONG_PASSWORD to (UiErrorKind.FIELD to R.string.state_error_wrong_password),
            ApiErrorType.INVALID_OTP to (UiErrorKind.FIELD to R.string.state_error_invalid_otp),
            ApiErrorType.INVALID_RESET_TOKEN to (UiErrorKind.FIELD to R.string.state_error_invalid_reset),
            ApiErrorType.UNAUTHORIZED to (UiErrorKind.SESSION to R.string.state_error_session),
            ApiErrorType.INVALID_CREDENTIALS to (UiErrorKind.FIELD to R.string.state_error_credentials),
            ApiErrorType.FORBIDDEN to (UiErrorKind.GENERAL to R.string.state_error_forbidden),
            ApiErrorType.LEVEL_LOCKED to (UiErrorKind.LOCKED to R.string.state_error_level_locked),
            ApiErrorType.TOPIC_LOCKED to (UiErrorKind.LOCKED to R.string.state_error_topic_locked),
            ApiErrorType.ROUND_LOCKED to (UiErrorKind.LOCKED to R.string.state_error_round_locked),
            ApiErrorType.NOT_FOUND to (UiErrorKind.NOT_FOUND to R.string.state_error_missing),
            ApiErrorType.METHOD_NOT_ALLOWED to (UiErrorKind.GENERAL to R.string.state_error_general),
            ApiErrorType.EMAIL_TAKEN to (UiErrorKind.FIELD to R.string.state_error_email_taken),
            ApiErrorType.USERNAME_TAKEN to (UiErrorKind.FIELD to R.string.state_error_username_taken),
            ApiErrorType.ROUND_INCOMPLETE to (UiErrorKind.INCOMPLETE to R.string.state_error_incomplete),
            ApiErrorType.PAYLOAD_TOO_LARGE to (UiErrorKind.FIELD to R.string.state_error_too_large),
            ApiErrorType.VALIDATION_ERROR to (UiErrorKind.FIELD to R.string.state_error_invalid_input),
            ApiErrorType.RATE_LIMITED to (UiErrorKind.RATE_LIMITED to R.string.state_error_rate_limited),
            ApiErrorType.INTERNAL_ERROR to (UiErrorKind.SERVER to R.string.state_error_server),
            ApiErrorType.NETWORK to (UiErrorKind.CONNECTION to R.string.state_error_connection),
            ApiErrorType.UNKNOWN to (UiErrorKind.GENERAL to R.string.state_error_general),
        )
        assertEquals(ApiErrorType.entries.toSet(), cases.keys)
        cases.forEach { (type, expected) ->
            val actual = ErrorMapper.map(ApiFailure(type, "UNSAFE_TEXT"))
            assertEquals(type.name, expected, actual.kind to actual.message)
            assertEquals(type.name, actual, ErrorMapper.map(ApiFailure(type, "DIFFERENT_TEXT")))
        }
    }

    @Test fun validationUsesCodesAndPreservesNestedFieldIds() {
        val ui = ErrorMapper.map(ApiFailure(ApiErrorType.VALIDATION_ERROR, "unsafe", listOf(
            FieldError("email", "raw", "INVALID_FORMAT"),
            FieldError("password", "raw", "MIN_LENGTH"),
            FieldError("answers.0.questionId", "raw", "NEW_CODE"),
        )))
        assertEquals(R.string.state_field_format, ui.fieldMessages["email"])
        assertEquals(R.string.state_field_min_length, ui.fieldMessages["password"])
        assertEquals(R.string.state_field_invalid, ui.fieldMessages["answers.0.questionId"])
        assertFalse(ui.canRetry)
    }

    @Test fun onlyAnExplicitUnauthorizedEnvelopeSuggestsLogin() {
        assertEquals(UiErrorAction.SIGN_IN, ErrorMapper.map(ApiErrorType.UNAUTHORIZED).action)
        assertEquals(UiErrorAction.EDIT, ErrorMapper.map(ApiErrorType.INVALID_CREDENTIALS).action)
        assertEquals(UiErrorKind.GENERAL, ErrorMapper.map(ApiFailure(ApiErrorType.UNKNOWN, "", httpStatus = 401)).kind)
    }

    @Test fun rateLimitPreservesHeaderAndDefaultsWhenAbsent() {
        val failure = ApiFailure(ApiErrorType.RATE_LIMITED, "", retryAfterSeconds = 8)
        assertEquals(8L, ErrorMapper.map(failure).retryAfterSeconds)
        assertEquals(30L, ErrorMapper.map(failure.copy(retryAfterSeconds = null)).retryAfterSeconds)
        assertEquals(0L, ErrorMapper.map(failure.copy(retryAfterSeconds = 0)).retryAfterSeconds)
        assertEquals(UiErrorKind.RATE_LIMITED, ErrorMapper.map(failure.copy(type = ApiErrorType.UNKNOWN, httpStatus = 429)).kind)
    }

    @Test fun onlyServerErrorsExposeCanonicalRequestIds() {
        val id = "9b1f3c2e-6a3d-4f0a-8b58-0c2f4d1d7a11"
        val failure = ApiFailure(ApiErrorType.INTERNAL_ERROR, "", traceId = id)
        assertEquals(id, ErrorMapper.map(failure).traceId)
        assertNull(ErrorMapper.map(failure.copy(type = ApiErrorType.NOT_FOUND)).traceId)
        assertNull(ErrorMapper.map(failure.copy(traceId = "raw server content")).traceId)
    }

    @Test fun nonEnvelopeHttpResponsesRemainRecoverable() {
        for (status in listOf(502, 503)) {
            val error = ErrorMapper.map(ApiFailure(ApiErrorType.UNKNOWN, "<html>raw</html>", httpStatus = status))
            assertEquals(UiErrorKind.SERVER, error.kind)
            assertTrue(error.canRetry)
        }
        val malformed = ApiFailure(ApiErrorType.UNKNOWN, "", httpStatus = 200, transportIssue = TransportIssue.INVALID_RESPONSE)
        assertEquals(UiErrorKind.INVALID_RESPONSE, ErrorMapper.map(malformed).kind)
    }

    @Test fun clientFailuresHaveDistinctMessages() {
        val cases = mapOf(
            UnknownHostException("unsafe host") to UiErrorKind.CONNECTION,
            ConnectException("unsafe host") to UiErrorKind.CONNECTION,
            SocketTimeoutException("unsafe host") to UiErrorKind.TIMEOUT,
            SSLHandshakeException("unsafe cert") to UiErrorKind.SECURE_CONNECTION,
            SerializationException("unsafe payload") to UiErrorKind.INVALID_RESPONSE,
            IllegalStateException("unsafe throwable") to UiErrorKind.GENERAL,
        )
        cases.forEach { (error, kind) -> assertEquals(kind, ErrorMapper.map(error).kind) }
    }

    @Test(expected = CancellationException::class)
    fun cancellationIsNotAnErrorState() {
        ErrorMapper.map(CancellationException("cancelled"))
    }
}
