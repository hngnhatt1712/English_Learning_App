package com.nhom21.english_learning_app.domain.model

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import kotlin.time.ExperimentalTime
import kotlin.time.Instant

// The server counts days in Vietnam, so dates must never follow the time zone of the device.
private val vietnam get() = TimeZone.getTimeZone("Asia/Ho_Chi_Minh")

/** The day the server counts by. A word is remembered a little less every day, even without a review. */
internal fun vietnamDay(millis: Long): Long =
    (millis + vietnam.getOffset(millis)).floorDiv(24 * 60 * 60 * 1000L)

/** The calendar date in Vietnam of a server instant such as `2027-01-07T17:00:00Z`. Null when it is unreadable. */
@OptIn(ExperimentalTime::class)
internal fun vietnamDate(instant: String, pattern: String, locale: Locale): String? {
    val millis = try {
        Instant.parse(instant).toEpochMilliseconds()
    } catch (_: IllegalArgumentException) {
        return null
    }
    return SimpleDateFormat(pattern, locale).apply { timeZone = vietnam }.format(Date(millis))
}
