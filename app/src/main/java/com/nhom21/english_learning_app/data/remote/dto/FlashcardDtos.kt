package com.nhom21.english_learning_app.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class FlashcardLibraryItemDto(
    val id: String,
    val topicId: String,
    val topicName: String,
    val word: String,
    val meaning: String,
    val partOfSpeech: String,
    val phonetic: String,
    val example: String?,
    val imageUrl: String?,
    val audioUrl: String,
    val addedAt: String?,
    val status: VocabularyStatusDto = VocabularyStatusDto.UNKNOWN,
    val nextReviewAt: String?,
)

@Serializable
data class FlashcardDto(
    val vocabulary: VocabularyDto,
    val repetitionCount: Int,
    val intervalDays: Int,
    val easeFactor: Double,
    val lastReviewedAt: String?,
    val nextReviewAt: String,
)

/** Request-only enum: only the four ratings accepted by the server can be sent. */
@Serializable
enum class SrsRatingDto {
    @SerialName("again") AGAIN,
    @SerialName("hard") HARD,
    @SerialName("good") GOOD,
    @SerialName("easy") EASY,
}

@Serializable
data class FlashcardReviewRequest(
    val vocabularyId: String,
    val rating: SrsRatingDto,
)

@Serializable
data class FlashcardReviewResultDto(
    val vocabularyId: String,
    val status: VocabularyStatusDto = VocabularyStatusDto.UNKNOWN,
    val repetitionCount: Int,
    val intervalDays: Int,
    val easeFactor: Double,
    val nextReviewAt: String,
    val streak: StreakDto,
)
