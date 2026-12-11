package com.nhom21.english_learning_app.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
enum class GrammarModeDto(private val wireValue: String) {
    @SerialName("practice") PRACTICE("practice"),
    @SerialName("quiz") QUIZ("quiz");

    // Retrofit query conversion uses toString, not the JSON enum serializer.
    override fun toString(): String = wireValue
}

@Serializable
data class GrammarLessonSummaryDto(
    val id: String,
    val levelId: String,
    val title: String,
    val orderIndex: Int,
    val bestScorePercent: Double?,
)

@Serializable
data class GrammarLessonDetailDto(
    val id: String,
    val levelId: String,
    val title: String,
    val explanation: String,
    val example: String,
    val practiceQuestionCount: Int,
    val quizQuestionCount: Int,
    val bestScorePercent: Double?,
)

@Serializable
data class GrammarQuizDto(
    val grammarLessonId: String,
    val mode: GrammarModeDto,
    val totalQuestions: Int,
    val questions: List<QuestionDto>,
)

@Serializable
data class SubmitGrammarQuizRequest(
    val grammarLessonId: String,
    val answers: List<SubmitRoundAnswer>,
)
