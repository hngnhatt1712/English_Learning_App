package com.nhom21.english_learning_app.data.remote.mapper

import com.nhom21.english_learning_app.data.remote.dto.FlashcardDto
import com.nhom21.english_learning_app.data.remote.dto.FlashcardLibraryItemDto
import com.nhom21.english_learning_app.data.remote.dto.FlashcardReviewResultDto
import com.nhom21.english_learning_app.domain.model.FlashcardRatingReceipt
import com.nhom21.english_learning_app.domain.model.FlashcardWord
import com.nhom21.english_learning_app.domain.model.ReviewFlashcard
import com.nhom21.english_learning_app.domain.model.Streak

internal fun FlashcardLibraryItemDto.toDomain() = FlashcardWord(id, topicId, topicName, word, meaning,
    phonetic, example, imageUrl, audioUrl, addedAt, nextReviewAt, partOfSpeech, status.toDomain(),
    intervalDays, retrievability.asProbability(), memoryLevel?.toDomain())

internal fun FlashcardDto.toDomain() = ReviewFlashcard(vocabulary.toDomain(), repetitionCount,
    intervalDays, easeFactor, lastReviewedAt, nextReviewAt,
    retrievability.asProbability(), memoryLevel?.toDomain(), intervalPreview?.toDomain())

internal fun FlashcardReviewResultDto.toDomain() = FlashcardRatingReceipt(vocabularyId,
    repetitionCount, intervalDays, easeFactor, nextReviewAt, status.toDomain(),
    Streak(streak.current, streak.lastLearningDate, streak.learnedToday),
    memory?.toDomain(), memoryLevel?.toDomain())
