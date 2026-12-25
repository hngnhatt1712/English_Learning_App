package com.nhom21.english_learning_app.domain.model

/** Input limits of the memory simulation (api-contract section 7.7). */
object MemorySimulationLimits {
    val TARGET_RETENTION_PERCENT = 80..95
    val REVIEW_COUNT = 1..20
    val DAY = 0..365
}

/** [day] counts from the first review, which is day 0. */
data class SimulatedReviewInput(val day: Int, val rating: FlashcardRating)

/** Holds whatever the learner entered. Call [validate] before sending; the server has the final say. */
data class MemorySimulationInput(
    val targetRetentionPercent: Int,
    val reviews: List<SimulatedReviewInput>,
)

sealed interface MemorySimulationIssue {
    data object TargetRetentionOutOfRange : MemorySimulationIssue
    data object ReviewCountOutOfRange : MemorySimulationIssue

    /** Issues of one review; [index] is its position in [MemorySimulationInput.reviews]. */
    sealed interface Review : MemorySimulationIssue { val index: Int }
    data class DayOutOfRange(override val index: Int) : Review
    data class FirstDayNotZero(override val index: Int = 0) : Review
    data class DayBeforePrevious(override val index: Int) : Review
}

/** Every issue found, at most one per review. Empty when the input can be sent. */
fun MemorySimulationInput.validate(): List<MemorySimulationIssue> = buildList {
    if (targetRetentionPercent !in MemorySimulationLimits.TARGET_RETENTION_PERCENT) {
        add(MemorySimulationIssue.TargetRetentionOutOfRange)
    }
    if (reviews.size !in MemorySimulationLimits.REVIEW_COUNT) add(MemorySimulationIssue.ReviewCountOutOfRange)
    reviews.forEachIndexed { index, review ->
        when {
            review.day !in MemorySimulationLimits.DAY -> add(MemorySimulationIssue.DayOutOfRange(index))
            index == 0 && review.day != 0 -> add(MemorySimulationIssue.FirstDayNotZero())
            index > 0 && review.day < reviews[index - 1].day -> add(MemorySimulationIssue.DayBeforePrevious(index))
        }
    }
}

/** Both algorithms applied to the same reviews, in the order they were sent. Days count from the first review. */
data class MemorySimulation(
    val targetRetention: Double,
    val fsrsReviews: List<FsrsSimulatedReview>,
    /** Draw each segment on its own so that the jump at every review stays visible. */
    val fsrsSegments: List<SimulationSegment>,
    /** SM-2 has no curve because it does not predict a probability. */
    val sm2Reviews: List<Sm2SimulatedReview>,
)

data class FsrsSimulatedReview(
    val day: Int,
    val rating: ReviewedRating,
    /** Before this review. Null for the first one. */
    val predictedRetrievability: Double?,
    val stability: Double,
    val difficulty: Double,
    val intervalDays: Int,
    val nextReviewDay: Int,
)

data class SimulationSegment(val startDay: Int, val endDay: Int, val points: List<MemoryCurvePoint>)

sealed interface Sm2SimulatedReview {
    val day: Int
    val rating: ReviewedRating

    data class Scheduled(
        override val day: Int,
        override val rating: ReviewedRating,
        val easeFactor: Double,
        val intervalDays: Int,
        val nextReviewDay: Int,
    ) : Sm2SimulatedReview

    /** The interval grew past what the server can represent. */
    data class OutOfRange(override val day: Int, override val rating: ReviewedRating) : Sm2SimulatedReview
}
