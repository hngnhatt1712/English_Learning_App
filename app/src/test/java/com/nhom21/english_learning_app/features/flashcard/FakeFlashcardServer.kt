package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import com.nhom21.english_learning_app.domain.model.FlashcardPage
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.FlashcardRatingReceipt
import com.nhom21.english_learning_app.domain.model.FlashcardWord
import com.nhom21.english_learning_app.domain.model.IntervalPreview
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemorySimulation
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard
import com.nhom21.english_learning_app.domain.model.Streak
import com.nhom21.english_learning_app.domain.model.Vocabulary
import com.nhom21.english_learning_app.domain.model.VocabularyStatus
import com.nhom21.english_learning_app.domain.model.WordMemory

/** Keeps a due queue like the backend: a forgotten word stays due with FSRS and leaves the queue with SM-2. */
internal class FakeFlashcardServer(vararg words: String, private val forgottenStaysDue: Boolean = true) : FlashcardRepository {
    val due = words.toMutableList()

    /** Every POST that reached the server, saved or not. */
    val posts = mutableListOf<Pair<String, FlashcardRating>>()
    val saved = mutableListOf<Pair<String, FlashcardRating>>()
    val pages = mutableListOf<Int>()

    /** Runs before the answer is computed. Return a failure to replace the answer. */
    var onReview: suspend (page: Int) -> ApiFailure? = { null }
    var onRate: suspend (id: String) -> ApiFailure? = { null }

    /** Runs after the page was built, so its content is already fixed. */
    var afterPage: suspend (page: Int) -> Unit = {}

    override suspend fun review(session: SessionSnapshot, page: Int, limit: Int): ApiResult<FlashcardPage<ReviewFlashcard>> {
        pages += page
        onReview(page)?.let { return ApiResult.Failure(it) }
        val items = due.drop((page - 1) * limit).take(limit).map { id ->
            card(id).copy(lastReviewedAt = memories[id]?.lastReviewedAt)
        }
        val data = FlashcardPage(items, due.size, page, limit, (due.size + limit - 1) / limit)
        afterPage(page)
        return ApiResult.Success(data)
    }

    override suspend fun rate(session: SessionSnapshot, id: String, rating: FlashcardRating): ApiResult<FlashcardRatingReceipt> {
        posts += id to rating
        onRate(id)?.let { return ApiResult.Failure(it) }
        save(id, rating)
        return ApiResult.Success(FlashcardRatingReceipt(id, 1, 0, 2.5, "2026-12-25T00:00:00Z",
            VocabularyStatus.LEARNING, Streak(1, "2026-12-25", true)))
    }

    fun save(id: String, rating: FlashcardRating) {
        saved += id to rating
        if (rating != FlashcardRating.AGAIN || !forgottenStaysDue) due -= id
    }

    /** The saved words, in server order. */
    val library = mutableListOf<FlashcardWord>()

    /** Pages read for the list. The scan for topic chips is left out. */
    val listPages = mutableListOf<Int>()
    var onList: suspend (page: Int) -> ApiFailure? = { null }

    /** Runs after the page was built, so its content is already fixed. */
    var afterList: suspend (page: Int) -> Unit = {}

    override suspend fun library(session: SessionSnapshot, topicId: String?, search: String?, page: Int, limit: Int):
        ApiResult<FlashcardPage<FlashcardWord>> {
        val list = limit != 100
        if (list) {
            listPages += page
            onList(page)?.let { return ApiResult.Failure(it) }
        }
        val found = library.filter { (topicId == null || it.topicId == topicId) && (search == null || search in it.word) }
        val data = FlashcardPage(found.drop((page - 1) * limit).take(limit), found.size, page, limit, (found.size + limit - 1) / limit)
        if (list) afterList(page)
        return ApiResult.Success(data)
    }

    /** Memory details by word ID. A missing word is no longer a flashcard. */
    val memories = mutableMapOf<String, WordMemory>()
    val memoryReads = mutableListOf<String>()
    var onMemory: suspend () -> ApiFailure? = { null }

    /** Runs after the answer was built, so its content is already fixed. */
    var afterMemory: suspend () -> Unit = {}

    override suspend fun memory(session: SessionSnapshot, vocabularyId: String): ApiResult<WordMemory> {
        memoryReads += vocabularyId
        onMemory()?.let { return ApiResult.Failure(it) }
        val word = memories[vocabularyId]
        afterMemory()
        return word?.let { ApiResult.Success(it) } ?: ApiResult.Failure(http(404, ApiErrorType.NOT_FOUND))
    }

    override suspend fun simulate(session: SessionSnapshot, input: MemorySimulationInput): ApiResult<MemorySimulation> =
        error("Not used by the review screen")

    companion object {
        val Offline = ApiFailure(ApiErrorType.NETWORK, "")
        fun http(status: Int, type: ApiErrorType) = ApiFailure(type, "", httpStatus = status)

        fun word(id: String, topic: String = "topic", level: MemoryLevel? = MemoryLevel.FAIR, days: Int? = 2, r: Double? = 0.8) =
            FlashcardWord(id, topic, "Topic $topic", word = id, meaning = "meaning of $id", phonetic = "/$id/", example = null,
                imageUrl = null, audioUrl = "https://example.invalid/$id.mp3", addedAt = null, nextReviewAt = null,
                partOfSpeech = "noun", status = VocabularyStatus.LEARNING, intervalDays = days, retrievability = r, memoryLevel = level)

        fun card(id: String) = ReviewFlashcard(
            vocabulary = Vocabulary(id, "topic", "level", word = id, meaning = "meaning of $id", partOfSpeech = "noun",
                phonetic = "/$id/", example = null, imageUrl = null, audioUrl = "https://example.invalid/$id.mp3",
                status = VocabularyStatus.IN_FLASHCARD, isInFlashcard = true),
            repetitionCount = 0, intervalDays = 0, easeFactor = 2.5, lastReviewedAt = null,
            nextReviewAt = "2026-12-25T00:00:00Z", intervalPreview = IntervalPreview(0, 1, 2, 8),
        )
    }
}
