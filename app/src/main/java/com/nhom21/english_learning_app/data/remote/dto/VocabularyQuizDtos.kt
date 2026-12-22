package com.nhom21.english_learning_app.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class VocabularyQuizDto(val topicId: String, val totalQuestions: Int, val questions: List<QuestionDto>)

@Serializable
data class SubmitVocabularyQuizRequest(val topicId: String, val answers: List<SubmitRoundAnswer>)

@Serializable
enum class QuizKindDto {
    @SerialName("vocabulary_quiz") VOCABULARY_QUIZ,
    @SerialName("grammar_quiz") GRAMMAR_QUIZ,
    @SerialName("unknown") UNKNOWN,
}

@Serializable
data class QuizResultDto(
    val quizAttemptId: String,
    val kind: QuizKindDto = QuizKindDto.UNKNOWN,
    val totalQuestions: Int,
    val correctCount: Int,
    val scorePercent: Double,
    val passed: Boolean,
    val results: List<QuestionResultDto>,
    val streak: StreakDto,
    val completedAt: String,
)
