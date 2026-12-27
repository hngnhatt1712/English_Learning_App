package com.nhom21.english_learning_app.domain.model

data class FlashcardPage<T>(
    val items: List<T>, val total: Int, val page: Int, val limit: Int, val totalPages: Int,
)

data class FlashcardWord(
    val id: String, val topicId: String, val topicName: String,
    val word: String, val meaning: String, val phonetic: String,
    val example: String?, val imageUrl: String?, val audioUrl: String,
    val addedAt: String?, val nextReviewAt: String?,
    val partOfSpeech: String,
    val status: VocabularyStatus,
    /** Null when the word has never been reviewed. */
    val intervalDays: Int? = null,
    val retrievability: Double? = null,
    val memoryLevel: MemoryLevel? = null,
)

data class ReviewFlashcard(
    val vocabulary: Vocabulary,
    val repetitionCount: Int, val intervalDays: Int, val easeFactor: Double,
    val lastReviewedAt: String?, val nextReviewAt: String,
    val retrievability: Double? = null,
    val memoryLevel: MemoryLevel? = null,
    val intervalPreview: IntervalPreview? = null,
)

enum class FlashcardRating { AGAIN, HARD, GOOD, EASY }

data class FlashcardRatingReceipt(
    val vocabularyId: String, val repetitionCount: Int, val intervalDays: Int,
    val easeFactor: Double, val nextReviewAt: String,
    val status: VocabularyStatus, val streak: Streak,
    /** State after the rating. Null when the server schedules with SM-2. */
    val memory: MemoryState? = null,
    val memoryLevel: MemoryLevel? = null,
)
