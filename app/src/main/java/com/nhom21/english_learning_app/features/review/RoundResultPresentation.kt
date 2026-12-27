package com.nhom21.english_learning_app.features.review

import java.math.BigDecimal
import java.math.RoundingMode
import java.text.NumberFormat
import java.util.Locale

internal data class RepairedItems(val count: Int, val total: Int)

/** Preserve the server's decimal value; one fractional digit matches the existing Result convention. */
internal fun formatRoundPercent(
    value: Double, locale: Locale = Locale.getDefault(), minimumFractionDigits: Int = 1,
): String {
    val decimal = BigDecimal.valueOf(value).stripTrailingZeros()
    return NumberFormat.getNumberInstance(locale).apply {
        isGroupingUsed = false
        this.minimumFractionDigits = minimumFractionDigits
        maximumFractionDigits = decimal.scale().coerceAtLeast(minimumFractionDigits)
        roundingMode = RoundingMode.UNNECESSARY
    }.format(decimal)
}
