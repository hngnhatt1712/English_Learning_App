package com.nhom21.english_learning_app.domain.model

/** What to show about how well a word is remembered (api-contract section 11.5). */
sealed interface MemoryDisplay {
    data object NotReviewed : MemoryDisplay

    /** Just forgotten and due again today. Its retrievability is 1.0, so a percentage would mislead. */
    data object ReviewToday : MemoryDisplay

    /** [percent] is null when the server sent a level without a usable retrievability. */
    data class Level(val strength: MemoryStrength, val percent: Int?) : MemoryDisplay

    companion object {
        /** Null means: show nothing and leave no gap. The order of the checks matters. */
        fun of(level: MemoryLevel?, intervalDays: Int?, retrievability: Double?): MemoryDisplay? {
            val strength = when (level) {
                null, MemoryLevel.UNKNOWN -> return null
                MemoryLevel.NOT_REVIEWED -> return NotReviewed
                MemoryLevel.FORGETTING -> MemoryStrength.FADING
                MemoryLevel.FAIR -> MemoryStrength.FAIR
                MemoryLevel.STRONG -> MemoryStrength.STRONG
            }
            if (needsReviewToday(level, intervalDays)) return ReviewToday
            return Level(strength, retrievability?.let(::retrievabilityPercent))
        }
    }
}

enum class MemoryStrength { FADING, FAIR, STRONG }

val FlashcardWord.memoryDisplay: MemoryDisplay?
    get() = MemoryDisplay.of(memoryLevel, intervalDays, retrievability)
