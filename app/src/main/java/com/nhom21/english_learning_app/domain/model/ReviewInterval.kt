package com.nhom21.english_learning_app.domain.model

/** Display bucket for an interval chosen by the server (api-contract section 11.5). */
sealed interface ReviewInterval {
    data object Today : ReviewInterval
    data class Days(val count: Int) : ReviewInterval
    data class Months(val count: Int) : ReviewInterval
    data class Years(val count: Int) : ReviewInterval

    companion object {
        private const val DAYS_PER_MONTH = 30
        private const val DAYS_PER_YEAR = 365

        /** Months and years round half up. Null when there is nothing trustworthy to show. */
        fun of(days: Int?): ReviewInterval? = when {
            days == null || days < 0 -> null
            days == 0 -> Today
            days < DAYS_PER_MONTH -> Days(days)
            days < DAYS_PER_YEAR -> Months(roundHalfUp(days, DAYS_PER_MONTH))
            else -> Years(roundHalfUp(days, DAYS_PER_YEAR))
        }

        private fun roundHalfUp(days: Int, unit: Int): Int = ((days.toLong() + unit / 2) / unit).toInt()
    }
}

fun IntervalPreview.daysFor(rating: FlashcardRating): Int = when (rating) {
    FlashcardRating.AGAIN -> again
    FlashcardRating.HARD -> hard
    FlashcardRating.GOOD -> good
    FlashcardRating.EASY -> easy
}
