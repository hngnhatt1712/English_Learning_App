package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.core.network.TransportIssue
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard
import com.nhom21.english_learning_app.domain.usecase.GetFlashcardReviewUseCase
import com.nhom21.english_learning_app.domain.usecase.GetWordMemoryUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitFlashcardRatingUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import java.time.Instant
import java.time.format.DateTimeParseException
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

private const val RatingCommitGraceMillis = 2_000L

@HiltViewModel
internal class FlashcardViewModel internal constructor(
    tokens: TokenManager,
    private val getReview: GetFlashcardReviewUseCase,
    private val submit: SubmitFlashcardRatingUseCase,
    private val getMemory: GetWordMemoryUseCase,
    private val pageSize: Int,
) : FlashcardSessionViewModel(tokens) {
    @Inject constructor(
        tokens: TokenManager,
        getReview: GetFlashcardReviewUseCase,
        submit: SubmitFlashcardRatingUseCase,
        getMemory: GetWordMemoryUseCase,
    ) : this(tokens, getReview, submit, getMemory, 100)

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

    /** Retry the failed read. Only an explicit rating tap can send a POST. */
    fun retry() {
        val state = mutable.value
        val owner = session ?: return
        val loading = when (val phase = state.phase) {
            is ReviewPhase.LoadFailed -> ReviewPhase.Loading
            is ReviewPhase.CheckFailed -> ReviewPhase.Checking(pass = null)
            is ReviewPhase.Unconfirmed -> ReviewPhase.Verifying(phase.pass, phase.rating, phase.waitForCommit)
            else -> return
        }
        if (!mutable.compareAndSet(state, state.copy(phase = loading))) return
        val epoch = generation
        request = viewModelScope.launch {
            if (loading is ReviewPhase.Verifying) verifyRating(owner, epoch, loading)
            else loadQueue(owner, epoch)
        }
    }

    fun leave() {
        request?.cancel()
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
        state.copy(phase = if (state.phase is ReviewPhase.Checking) ReviewPhase.CheckFailed(error)
            else ReviewPhase.LoadFailed(error))
    }

    private fun showQueue(requested: Long, cards: List<ReviewFlashcard>, due: Int) {
        val state = mutable.value
        val rated = state.progress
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
        mutable.compareAndSet(state, state.copy(phase = phase.copy(back = !phase.back, rejected = null, notSaved = false)))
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
            currentCoroutineContext().ensureActive()
            when (result) {
                is ApiResult.Success -> if (result.data.vocabularyId == key.vocabularyId) {
                    markChanged(confirmed = true)
                    advance(owner, epoch, pass, state.progress.rated(key.vocabularyId, rating))
                } else {
                    beginVerification(owner, epoch, pass, rating, waitForCommit = false)
                }
                is ApiResult.Failure -> {
                    val status = result.error.httpStatus
                    when {
                        result.error.transportIssue == TransportIssue.PRE_CONNECTION -> showNotSaved(pass)
                        // A timeout or server error can arrive after the rating has been committed.
                        status == null || status !in 400..499 || status == 408 -> beginVerification(
                            owner, epoch, pass, rating,
                            waitForCommit = status == 408 || result.error.transportIssue == TransportIssue.TIMEOUT,
                        )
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

    private fun showNotSaved(pass: ReviewPass) {
        mutable.update { it.copy(phase = ReviewPhase.Reviewing(pass, back = true, notSaved = true)) }
    }

    private suspend fun beginVerification(
        owner: SessionSnapshot,
        epoch: Long,
        pass: ReviewPass,
        rating: FlashcardRating,
        waitForCommit: Boolean,
    ) {
        val phase = ReviewPhase.Verifying(pass, rating, waitForCommit)
        mutable.update { it.copy(phase = phase) }
        markChanged(confirmed = false)
        verifyRating(owner, epoch, phase)
    }

    private suspend fun verifyRating(
        owner: SessionSnapshot,
        epoch: Long,
        phase: ReviewPhase.Verifying,
    ) {
        val pass = phase.pass
        val card = pass.card
        val vocabularyId = card.vocabulary.id
        var waitForCommit = phase.waitForCommit
        while (current(owner, epoch)) {
            val result = getMemory(owner, vocabularyId)
            if (!current(owner, epoch)) return
            currentCoroutineContext().ensureActive()
            val outcome = when (result) {
                is ApiResult.Success -> if (result.data.vocabularyId == vocabularyId) {
                    compareReviewTime(card.lastReviewedAt, result.data.lastReviewedAt)
                } else Verification.Unknown
                is ApiResult.Failure -> if (result.error.httpStatus == 404) Verification.Removed
                    else Verification.Unknown
            }
            when (outcome) {
                Verification.Saved -> {
                    markChanged(confirmed = true)
                    advance(owner, epoch, pass, mutable.value.progress.rated(vocabularyId, phase.rating))
                }
                Verification.Removed -> {
                    advance(owner, epoch, pass, mutable.value.progress, removed = true)
                }
                Verification.Unchanged -> {
                    if (waitForCommit) {
                        waitForCommit = false
                        delay(RatingCommitGraceMillis)
                        continue
                    }
                    showNotSaved(pass)
                }
                Verification.Unknown -> mutable.update {
                    it.copy(phase = ReviewPhase.Unconfirmed(pass, phase.rating, waitForCommit))
                }
            }
            return
        }
    }

    private enum class Verification { Saved, Unchanged, Removed, Unknown }

    private fun compareReviewTime(before: String?, after: String?): Verification =
        try {
            val previous = before?.let(Instant::parse)
            val latest = after?.let(Instant::parse)
            when {
                latest == previous -> Verification.Unchanged
                latest != null && (previous == null || latest > previous) -> Verification.Saved
                else -> Verification.Unknown
            }
        } catch (_: DateTimeParseException) {
            Verification.Unknown
        }

    /** Running out of downloaded cards proves nothing: only the server knows whether words are still due. */
    private suspend fun advance(owner: SessionSnapshot, epoch: Long, pass: ReviewPass, progress: ReviewProgress,
        removed: Boolean = false) {
        val next = pass.next()
        if (next != null) {
            mutable.update { it.copy(progress = progress, phase = ReviewPhase.Reviewing(next, previousRemoved = removed)) }
        } else {
            mutable.update { it.copy(progress = progress, phase = ReviewPhase.Checking(pass)) }
            loadQueue(owner, epoch)
        }
    }
}
