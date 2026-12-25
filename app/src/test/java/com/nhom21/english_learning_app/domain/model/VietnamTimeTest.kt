package com.nhom21.english_learning_app.domain.model

import java.util.Locale
import java.util.TimeZone
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class VietnamTimeTest {
    private val vi = Locale.forLanguageTag("vi")

    /** The first instant is midnight in Vietnam, one day later than in the text the server sends. */
    @Test
    fun datesAreVietnameseOnEveryDevice() = inEveryZone { zone ->
        assertEquals(zone, "08/01/2027", vietnamDate("2027-01-07T17:00:00Z", "dd/MM/yyyy", vi))
        assertEquals(zone, "07/01/2027", vietnamDate("2027-01-07T16:59:59Z", "dd/MM/yyyy", vi))
        assertEquals(zone, "31/12/2026", vietnamDate("2026-12-30T17:00:00Z", "dd/MM/yyyy", vi))
        assertEquals(zone, "Jan 8, 2027", vietnamDate("2027-01-07T17:00:00Z", "MMM d, yyyy", Locale.ENGLISH))
    }

    @Test
    fun aNewDayStartsAtMidnightInVietnam() = inEveryZone { zone ->
        val midnight = 1_799_341_200_000L // 2027-01-07T17:00:00Z
        assertEquals(zone, 1, vietnamDay(midnight) - vietnamDay(midnight - 1))
        assertEquals(zone, 0, vietnamDay(midnight + 24 * 60 * 60 * 1000L - 1) - vietnamDay(midnight))
    }

    @Test
    fun fractionsOfASecondAreAccepted() =
        assertEquals("13/12/2026", vietnamDate("2026-12-13T00:12:34.123456Z", "dd/MM/yyyy", vi))

    @Test
    fun anUnreadableInstantHasNoDate() {
        assertNull(vietnamDate("", "dd/MM/yyyy", vi))
        assertNull(vietnamDate("2027-01-07", "dd/MM/yyyy", vi))
    }

    private fun inEveryZone(check: (String) -> Unit) {
        val original = TimeZone.getDefault()
        try {
            for (zone in listOf("America/New_York", "Asia/Tokyo", "UTC")) {
                TimeZone.setDefault(TimeZone.getTimeZone(zone))
                check(zone)
            }
        } finally {
            TimeZone.setDefault(original)
        }
    }
}
