package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard

/** The same word gets a new key in every pass, so it always comes back face up and can be rated again. */
internal data class ReviewCardKey(val ownerGeneration: String, val queueGeneration: Long, val vocabularyId: String)

internal enum class ReviewPassKind {
    /** Nothing has been rated in this session yet. */
    First,

    /** Every card is a word the learner has just forgotten. */
    Forgotten,

    /** The server returned other due words too. */
    Mixed,
}

/** One queue downloaded from the server. A card is rated at most once per pass. */
internal data class ReviewPass(
    val generation: Long,
    val cards: List<ReviewFlashcard>,
    val kind: ReviewPassKind,
    val position: Int = 0,
) {
    init { require(position in cards.indices) }

    val card: ReviewFlashcard get() = cards[position]
    fun next(): ReviewPass? = if (position < cards.lastIndex) copy(position = position + 1) else null
}

/** Session counters. They survive every reload and are cleared only with the session itself. */
internal data class ReviewProgress(
    private val latest: Map<String, FlashcardRating> = emptyMap(),
    val ratings: Int = 0,
    val total: Int = 0,
) {
    /** Distinct words whose latest rating is not "again". */
    val done: Int get() = latest.count { it.value != FlashcardRating.AGAIN }

    fun isForgotten(vocabularyId: String): Boolean = latest[vocabularyId] == FlashcardRating.AGAIN

    fun rated(vocabularyId: String, rating: FlashcardRating): ReviewProgress =
        copy(latest = latest + (vocabularyId to rating), ratings = ratings + 1)

    fun withServerTotal(due: Int): ReviewProgress = copy(total = done + due)
}

internal data class RejectedRating(val rating: FlashcardRating, val error: ApiFailure)

/** A rating whose POST has no trustworthy answer. Only the server's queue can tell whether it was saved. */
internal data class UnconfirmedRating(val vocabularyId: String, val rating: FlashcardRating)

internal sealed interface ReviewPhase {
    /** The pass whose card is on screen, if any. */
    val pass: ReviewPass? get() = null

    /** First load: there is no queue to show yet. */
    data object Loading : ReviewPhase
    data class LoadFailed(val error: ApiFailure) : ReviewPhase

    /** The server has no due words and nothing was rated. */
    data object Empty : ReviewPhase

    /** The only phase in which a card can be flipped or rated. */
    data class Reviewing(
        override val pass: ReviewPass,
        val back: Boolean = false,
        val rejected: RejectedRating? = null,
        val previousRemoved: Boolean = false,
    ) : ReviewPhase

    data class Submitting(override val pass: ReviewPass, val rating: FlashcardRating) : ReviewPhase
    data class Unconfirmed(override val pass: ReviewPass, val rating: FlashcardRating) : ReviewPhase

    /** Asking the server what is still due. [pass] keeps the last card in place while waiting. */
    data class Checking(override val pass: ReviewPass?, val unconfirmed: UnconfirmedRating?) : ReviewPhase
    data class CheckFailed(val error: ApiFailure, val unconfirmed: UnconfirmedRating?) : ReviewPhase

    /** The server confirmed that nothing is due after at least one rating. */
    data object Complete : ReviewPhase
}

internal data class FlashcardUiState(
    val ownerGeneration: String? = null,
    val phase: ReviewPhase = ReviewPhase.Loading,
    val progress: ReviewProgress = ReviewProgress(),
) {
    val cardKey: ReviewCardKey? get() {
        val pass = phase.pass ?: return null
        return ownerGeneration?.let { ReviewCardKey(it, pass.generation, pass.card.vocabulary.id) }
    }
}
