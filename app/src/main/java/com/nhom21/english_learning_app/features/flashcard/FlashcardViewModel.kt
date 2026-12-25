package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard
import com.nhom21.english_learning_app.domain.usecase.GetFlashcardReviewUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitFlashcardRatingUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

@HiltViewModel
internal class FlashcardViewModel internal constructor(
    tokens: TokenManager,
    private val getReview: GetFlashcardReviewUseCase,
    private val submit: SubmitFlashcardRatingUseCase,
    private val pageSize: Int,
) : FlashcardSessionViewModel(tokens) {
    @Inject constructor(tokens: TokenManager, getReview: GetFlashcardReviewUseCase,
        submit: SubmitFlashcardRatingUseCase) : this(tokens, getReview, submit, 100)

    init { require(pageSize in 1..100) }
    private val mutable = MutableStateFlow(FlashcardUiState())
    val uiState = mutable.asStateFlow()
    private val changed = MutableStateFlow(0L)
    val changes = changed.asStateFlow()
    private var request: Job? = null
    private var queueGeneration = 0L
    private var notifiedChange = 0L
    private var confirmedChange = 0L

    init {
        // A new session, including another account, is the only thing that clears the progress.
        observeSession(reset = {
            request?.cancel()
            mutable.value = FlashcardUiState(ownerGeneration = session?.generation)
            changed.value = 0
            notifiedChange = 0
            confirmedChange = 0
        }, load = ::loadFirstQueue)
    }

    private fun loadFirstQueue() {
        val owner = session ?: return
        val epoch = generation
        request = viewModelScope.launch { loadQueue(owner, epoch) }
    }

    /** Never resends a rating: whatever failed, the next step is to ask the server for the queue. */
    fun retry() {
        val state = mutable.value
        val owner = session ?: return
        val loading = when (val phase = state.phase) {
            is ReviewPhase.LoadFailed -> ReviewPhase.Loading
            is ReviewPhase.CheckFailed -> ReviewPhase.Checking(pass = null, phase.unconfirmed)
            is ReviewPhase.Unconfirmed -> ReviewPhase.Checking(phase.pass,
                UnconfirmedRating(phase.pass.card.vocabulary.id, phase.rating))
            else -> return
        }
        if (!mutable.compareAndSet(state, state.copy(phase = loading))) return
        val epoch = generation
        request = viewModelScope.launch { loadQueue(owner, epoch) }
    }

    /**
     * Capture every page before rating. Offset pagination over a shrinking due queue would skip cards;
     * a word missed anyway is still due, so the check at the end of the pass picks it up.
     */
    private suspend fun loadQueue(owner: SessionSnapshot, epoch: Long) {
        val requested = ++queueGeneration
        val cards = FlashcardPageAccumulator<ReviewFlashcard> { it.vocabulary.id }
        var page = 1
        // Bounded: the accumulator rejects any page beyond its limits.
        while (true) {
            val result = getReview(owner, page, pageSize)
            if (!current(owner, epoch) || requested != queueGeneration) return
            when (result) {
                is ApiResult.Failure -> return showLoadError(result.error)
                is ApiResult.Success -> {
                    if (!cards.accept(page, result.data)) return showLoadError(ApiFailure(ApiErrorType.UNKNOWN, ""))
                    if (cards.finished(page)) return showQueue(requested, cards.items, result.data.total)
                }
            }
            page++
        }
    }

    private fun showLoadError(error: ApiFailure) = mutable.update { state ->
        val phase = state.phase
        state.copy(phase = if (phase is ReviewPhase.Checking) ReviewPhase.CheckFailed(error, phase.unconfirmed)
            else ReviewPhase.LoadFailed(error))
    }

    private fun showQueue(requested: Long, cards: List<ReviewFlashcard>, due: Int) {
        val state = mutable.value
        // A word that left the queue was rated. One that is still due is simply shown again.
        val saved = (state.phase as? ReviewPhase.Checking)?.unconfirmed
            ?.takeIf { rating -> cards.none { it.vocabulary.id == rating.vocabularyId } }
        val rated = if (saved == null) state.progress else state.progress.rated(saved.vocabularyId, saved.rating)
        val phase = when {
            cards.isNotEmpty() -> ReviewPhase.Reviewing(ReviewPass(requested, cards, kind = when {
                rated.ratings == 0 -> ReviewPassKind.First
                cards.all { rated.isForgotten(it.vocabulary.id) } -> ReviewPassKind.Forgotten
                else -> ReviewPassKind.Mixed
            }))
            rated.ratings > 0 -> ReviewPhase.Complete
            else -> ReviewPhase.Empty
        }
        mutable.value = state.copy(phase = phase, progress = rated.withServerTotal(due))
        if (saved != null) markChanged(confirmed = true)
    }

    fun consumeChange(): Pair<String, Boolean>? {
        val owner = mutable.value.ownerGeneration ?: return null
        val latest = changed.value
        if (latest == notifiedChange) return null
        val confirmed = confirmedChange > notifiedChange
        notifiedChange = latest
        return owner to confirmed
    }

    private fun markChanged(confirmed: Boolean) {
        val next = changed.value + 1
        if (confirmed) confirmedChange = next
        changed.value = next
    }

    fun flip(key: ReviewCardKey) {
        val state = mutable.value
        val phase = state.phase as? ReviewPhase.Reviewing ?: return
        if (state.cardKey != key) return
        mutable.compareAndSet(state, state.copy(phase = phase.copy(back = !phase.back, rejected = null)))
    }

    fun rate(key: ReviewCardKey, rating: FlashcardRating) {
        val state = mutable.value
        val phase = state.phase as? ReviewPhase.Reviewing ?: return
        if (state.cardKey != key || !phase.back) return
        val owner = session ?: return
        if (owner.generation != key.ownerGeneration) return
        val epoch = generation
        val pass = phase.pass
        if (!mutable.compareAndSet(state, state.copy(phase = ReviewPhase.Submitting(pass, rating)))) return
        request = viewModelScope.launch {
            if (!current(owner, epoch)) return@launch
            val result = submit(owner, key.vocabularyId, rating)
            if (!current(owner, epoch)) return@launch
            when (result) {
                is ApiResult.Success -> if (result.data.vocabularyId == key.vocabularyId) {
                    markChanged(confirmed = true)
                    advance(owner, epoch, pass, state.progress.rated(key.vocabularyId, rating))
                } else {
                    showUnconfirmed(pass, rating)
                }
                is ApiResult.Failure -> {
                    val status = result.error.httpStatus
                    when {
                        // No idempotency key / receipt lookup in the contract. Never blindly resend an ambiguous POST.
                        status == null || status !in 400..499 || status == 408 -> showUnconfirmed(pass, rating)
                        status == 404 -> {
                            markChanged(confirmed = false)
                            advance(owner, epoch, pass, state.progress, removed = true)
                        }
                        else -> mutable.update { it.copy(phase = ReviewPhase.Reviewing(pass, back = true,
                            rejected = RejectedRating(rating, result.error))) }
                    }
                }
            }
        }
    }

    private fun showUnconfirmed(pass: ReviewPass, rating: FlashcardRating) {
        mutable.update { it.copy(phase = ReviewPhase.Unconfirmed(pass, rating)) }
        markChanged(confirmed = false)
    }

    /** Running out of downloaded cards proves nothing: only the server knows whether words are still due. */
    private suspend fun advance(owner: SessionSnapshot, epoch: Long, pass: ReviewPass, progress: ReviewProgress,
        removed: Boolean = false) {
        val next = pass.next()
        if (next != null) {
            mutable.update { it.copy(progress = progress, phase = ReviewPhase.Reviewing(next, previousRemoved = removed)) }
        } else {
            mutable.update { it.copy(progress = progress, phase = ReviewPhase.Checking(pass, unconfirmed = null)) }
            loadQueue(owner, epoch)
        }
    }
}
