package com.nhom21.english_learning_app.core.network

import okhttp3.Headers

/** Retry-After can be a delay in seconds or an HTTP date. The caller only exposes it for 429. */
internal fun retryAfterSeconds(headers: Headers, nowMillis: Long = System.currentTimeMillis()): Long? {
    val value = headers["Retry-After"]?.trim() ?: return null
    if (value.isNotEmpty() && value.all { it in '0'..'9' }) return value.toLongOrNull()
    val remainingMillis = (headers.getDate("Retry-After")?.time ?: return null) - nowMillis
    return if (remainingMillis <= 0L) 0L else (remainingMillis - 1L) / 1_000L + 1L
}
