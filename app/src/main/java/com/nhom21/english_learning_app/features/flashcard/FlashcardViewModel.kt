package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard
import com.nhom21.english_learning_app.domain.model.FlashcardRatingReceipt
import com.nhom21.english_learning_app.domain.usecase.GetFlashcardReviewUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitFlashcardRatingUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class ReviewCardKey(val ownerGeneration: String, val queueGeneration: Long, val vocabularyId: String)

data class FlashcardUiState(
    val loading: Boolean = true,
    val cards: List<ReviewFlashcard> = emptyList(),
    val reviewed: Int = 0,
    val back: Boolean = false,
    val submitting: Boolean = false,
    val selected: FlashcardRating? = null,
    val error: ApiErrorType? = null,
    val uncertain: Boolean = false,
    val complete: Boolean = false,
    val loaded: Boolean = false,
    val ownerGeneration: String? = null,
    val queueGeneration: Long = 0,
    val loadingPage: Int? = null,
    val paginationLoading: Boolean = false,
    val paginationError: ApiErrorType? = null,
    val failedPage: Int? = null,
    val stale: Boolean = false,
    val lastReceipt: FlashcardRatingReceipt? = null,
) {
    val card: ReviewFlashcard? get() = cards.getOrNull(reviewed)
    val empty: Boolean get() = loaded && !loading && error == null && cards.isEmpty()
    val cardKey: ReviewCardKey? get() = card?.let { word -> ownerGeneration?.let { owner ->
        ReviewCardKey(owner, queueGeneration, word.vocabulary.id)
    } }
}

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
        observeSession(reset = {
            request?.cancel()
            mutable.value = FlashcardUiState(loading = session != null, ownerGeneration = session?.generation)
            changed.value = 0
            notifiedChange = 0
            confirmedChange = 0
        }, load = ::load)
    }

    /** Capture every page before rating. Offset pagination over a shrinking due queue would skip cards. */
    fun load() {
        val state = mutable.value
        if (request?.isActive == true || state.submitting || state.uncertain || state.reviewed > 0 || state.complete) return
        val owner = session ?: return
        val epoch = generation
        mutable.value = FlashcardUiState(ownerGeneration = owner.generation,
            queueGeneration = ++queueGeneration, loadingPage = 1)
        request = viewModelScope.launch {
            val cards = FlashcardPageAccumulator<ReviewFlashcard> { it.vocabulary.id }
            for (page in 1..FlashcardPageAccumulator.MAX_PAGES) {
                mutable.update { it.copy(loadingPage = page, paginationLoading = page > 1) }
                when (val result = getReview(owner, page, pageSize)) {
                    is ApiResult.Success -> {
                        if (!current(owner, epoch)) return@launch
                        if (!cards.accept(page, result.data)) {
                            failLoad(page, ApiErrorType.UNKNOWN)
                            return@launch
                        }
                        if (cards.finished(page)) break
                    }
                    is ApiResult.Failure -> {
                        if (current(owner, epoch)) failLoad(page, result.error.type)
                        return@launch
                    }
                }
            }
            if (current(owner, epoch)) mutable.update { it.copy(loading = false, cards = cards.items,
                loaded = true, loadingPage = null, paginationLoading = false) }
        }
    }

    fun consumeChange(): Pair<String, Boolean>? {
        val owner = mutable.value.ownerGeneration ?: return null
        val latest = changed.value
        if (latest == notifiedChange) return null
        val confirmed = confirmedChange > notifiedChange
        notifiedChange = latest
        return owner to confirmed
    }

    private fun failLoad(page: Int, error: ApiErrorType) {
        mutable.update { it.copy(loading = false, error = error, failedPage = page,
            loadingPage = null, paginationLoading = false, paginationError = error.takeIf { page > 1 }) }
    }

    fun flip(key: ReviewCardKey) {
        val state = mutable.value
        if (state.cardKey != key || state.submitting || state.uncertain || state.stale) return
        mutable.compareAndSet(state, state.copy(back = !state.back))
    }

    fun rate(key: ReviewCardKey, rating: FlashcardRating) {
        val state = mutable.value
        val card = state.card ?: return
        if (state.cardKey != key || !state.back || state.submitting || state.uncertain || state.stale) return
        val owner = session ?: return
        if (owner.generation != key.ownerGeneration) return
        val epoch = generation
        if (!mutable.compareAndSet(state, state.copy(submitting = true, selected = rating, error = null))) return
        request = viewModelScope.launch {
            if (!current(owner, epoch)) return@launch
            val result = submit(owner, card.vocabulary.id, rating)
            if (!current(owner, epoch)) return@launch
            when (result) {
                is ApiResult.Success -> {
                    if (result.data.vocabularyId != card.vocabulary.id) {
                        mutable.update { it.copy(submitting = false, uncertain = true, error = ApiErrorType.UNKNOWN) }
                        changed.value++
                    } else {
                        val done = state.reviewed + 1
                        mutable.value = state.copy(reviewed = done, back = false, submitting = false,
                            selected = null, error = null, complete = done == state.cards.size, lastReceipt = result.data)
                        confirmedChange = changed.value + 1
                        changed.value = confirmedChange
                    }
                }
                is ApiResult.Failure -> {
                    val status = result.error.httpStatus
                    // No idempotency key / receipt lookup in the contract. Never blindly resend an ambiguous POST.
                    val uncertain = status == null || status !in 400..499 || status == 408
                    val stale = status == 404
                    mutable.update { it.copy(submitting = false, error = result.error.type, uncertain = uncertain, stale = stale) }
                    if (uncertain || stale) changed.value++
                }
            }
        }
    }
}
