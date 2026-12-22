package com.nhom21.english_learning_app.core.network

import kotlinx.serialization.json.Json
import okhttp3.Headers
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import retrofit2.Response

class RetryAfterTest {
    @Test fun parsesSecondsDateAndInvalidValues() {
        fun headers(value: String) = Headers.Builder().add("Retry-After", value).build()
        assertEquals(7L, retryAfterSeconds(headers("7"), 0))
        assertEquals(0L, retryAfterSeconds(headers("0"), 0))
        assertEquals(8L, retryAfterSeconds(headers("Thu, 01 Jan 1970 00:00:08 GMT"), 0))
        assertEquals(0L, retryAfterSeconds(headers("Thu, 01 Jan 1970 00:00:08 GMT"), 9_000))
        assertNull(retryAfterSeconds(headers("not a delay"), 0))
        assertNull(retryAfterSeconds(headers("999999999999999999999999"), 0))
        assertNull(retryAfterSeconds(Headers.Builder().build(), 0))
    }

    @Test fun retrofitErrorPreservesHeaderEvenWithoutAnEnvelope() {
        val raw = okhttp3.Response.Builder()
            .code(429)
            .message("Rate limited")
            .protocol(Protocol.HTTP_1_1)
            .request(Request.Builder().url("http://localhost/").build())
            .header("Retry-After", "12")
            .build()
        val response = Response.error<Unit>("<html>non-envelope</html>".toResponseBody(), raw)
        val result = ApiErrorParser(Json).parse(response)
        assertEquals(429, result.httpStatus)
        assertEquals(12L, result.retryAfterSeconds)
    }
}
