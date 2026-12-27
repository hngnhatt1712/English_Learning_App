package com.nhom21.english_learning_app.core.network

import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.serialization.SerializationException
import retrofit2.Response
import java.io.IOException
import java.net.ConnectException
import java.net.NoRouteToHostException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import javax.net.ssl.SSLException

/** Executes one Retrofit call and maps the envelope before returning to the caller. */
internal suspend fun <D : Any, T> ApiErrorParser.callApi(
    call: suspend () -> Response<ApiResponse<D>>,
    map: (D) -> T,
): ApiResult<T> {
    return try {
        val response = call()
        if (!response.isSuccessful) {
            return ApiResult.Failure(parse(response))
        }

        val envelope = response.body()
        val data = envelope?.data
        if (envelope?.status == true && data != null) {
            ApiResult.Success(map(data))
        } else {
            val error = envelope?.error
            val failure = if (error != null) {
                fromEnvelope(error, envelope.message, response.code())
            } else {
                ApiFailure(
                    type = ApiErrorType.UNKNOWN,
                    message = if (envelope?.status == false) envelope.message else "Missing response data",
                    httpStatus = response.code(),
                    transportIssue = TransportIssue.INVALID_RESPONSE,
                )
            }
            ApiResult.Failure(failure)
        }
    } catch (error: IOException) {
        currentCoroutineContext().ensureActive()
        ApiResult.Failure(transportFailure(error))
    } catch (error: SerializationException) {
        currentCoroutineContext().ensureActive()
        ApiResult.Failure(transportFailure(error))
    }
}

/** Converts transport failures without retaining exception text in a UI-bound result. */
internal fun transportFailure(error: Throwable): ApiFailure = when (error) {
    is SocketTimeoutException -> ApiFailure(
        ApiErrorType.NETWORK, "Request timed out", transportIssue = TransportIssue.TIMEOUT,
    )
    is SSLException -> ApiFailure(
        ApiErrorType.NETWORK, "Secure connection failed", transportIssue = TransportIssue.SECURE_CONNECTION,
    )
    is UnknownHostException, is ConnectException, is NoRouteToHostException -> ApiFailure(
        ApiErrorType.NETWORK, "Connection could not be opened", transportIssue = TransportIssue.PRE_CONNECTION,
    )
    is IOException -> ApiFailure(
        ApiErrorType.NETWORK, "Network error", transportIssue = TransportIssue.CONNECTION,
    )
    is SerializationException -> ApiFailure(
        ApiErrorType.UNKNOWN, "Invalid response", transportIssue = TransportIssue.INVALID_RESPONSE,
    )
    else -> ApiFailure(ApiErrorType.UNKNOWN, "Unexpected client error")
}
