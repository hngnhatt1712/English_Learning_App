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
)

data class ReviewFlashcard(
    val vocabulary: Vocabulary,
    val repetitionCount: Int, val intervalDays: Int, val easeFactor: Double,
    val lastReviewedAt: String?, val nextReviewAt: String,
)

enum class FlashcardRating { AGAIN, HARD, GOOD, EASY }

data class FlashcardRatingReceipt(
    val vocabularyId: String, val repetitionCount: Int, val intervalDays: Int,
    val easeFactor: Double, val nextReviewAt: String,
    val status: VocabularyStatus, val streak: Streak,
)
