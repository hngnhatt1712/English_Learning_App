package com.nhom21.english_learning_app.core.network

import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import retrofit2.HttpException
import retrofit2.Response
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Robust error parser converting raw response bodies into typed [ApiFailure].
 * Guaranteed to never throw; falls back to [ApiErrorType.UNKNOWN] for non-envelope bodies.
 */
@Singleton
class ApiErrorParser @Inject constructor(
    private val json: Json
) {
    /**
     * Parses the error body string and HTTP status code into an [ApiFailure].
     */
    internal fun parse(error: HttpException): ApiFailure =
        error.response()?.let(::parse) ?: parse(null, error.code())

    internal fun parse(response: Response<*>): ApiFailure {
        val parsed = parse(response.errorBody()?.use { it.string() }, response.code())
        if (parsed.type != ApiErrorType.RATE_LIMITED && response.code() != 429) return parsed
        return parsed.copy(retryAfterSeconds = retryAfterSeconds(response.headers()))
    }

    fun parse(body: String?, httpStatus: Int?): ApiFailure {
        if (body.isNullOrBlank()) {
            return ApiFailure(
                type = ApiErrorType.UNKNOWN,
                message = "Empty error response",
                fieldErrors = emptyList(),
                httpStatus = httpStatus
            )
        }

        try {
            // First attempt: Standard ApiResponse envelope with ApiErrorBody
            val envelope = json.decodeFromString<ApiResponse<Unit>>(body)
            val errorBody = envelope.error
            if (errorBody != null) {
                return fromEnvelope(errorBody, envelope.message, httpStatus)
            }

            // Envelope present but error field is null
            if (envelope.message.isNotBlank()) {
                return ApiFailure(
                    type = ApiErrorType.UNKNOWN,
                    message = envelope.message,
                    fieldErrors = emptyList(),
                    httpStatus = httpStatus
                )
            }
        } catch (_: SerializationException) {
            // Fallback parsing below
        } catch (_: IllegalArgumentException) {
            // Fallback parsing below
        }

        // Second attempt: Fallback for FastAPI default error {"detail": "..."}
        try {
            val jsonElement = json.parseToJsonElement(body)
            val detailElement = jsonElement.jsonObject["detail"]?.jsonPrimitive?.content
            if (!detailElement.isNullOrBlank()) {
                return ApiFailure(
                    type = ApiErrorType.UNKNOWN,
                    message = detailElement,
                    fieldErrors = emptyList(),
                    httpStatus = httpStatus
                )
            }
        } catch (_: SerializationException) {
            // Non-JSON content (e.g., HTML, plain text)
        } catch (_: IllegalArgumentException) {
            // Non-JSON content
        } catch (_: IllegalStateException) {
            // Non-object JSON
        }

        // Final fallback: Non-envelope response preserving HTTP status
        return ApiFailure(
            type = ApiErrorType.UNKNOWN,
            message = "Unknown error occurred",
            fieldErrors = emptyList(),
            httpStatus = httpStatus
        )
    }

    internal fun fromEnvelope(error: ApiErrorBody, message: String, httpStatus: Int?): ApiFailure =
        ApiFailure(
            type = ApiErrorType.fromWire(error.type),
            message = error.detail ?: message,
            fieldErrors = error.errors.orEmpty().mapNotNull { item ->
                val field = item.field
                val fieldMessage = item.message
                if (!field.isNullOrBlank() && (fieldMessage != null || item.code != null)) {
                    FieldError(field, fieldMessage.orEmpty(), item.code)
                } else null
            },
            httpStatus = httpStatus,
            traceId = error.traceId,
        )
}
