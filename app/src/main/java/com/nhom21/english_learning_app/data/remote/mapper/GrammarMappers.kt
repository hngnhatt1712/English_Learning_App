package com.nhom21.english_learning_app.data.remote.mapper

import com.nhom21.english_learning_app.core.network.PaginatedData
import com.nhom21.english_learning_app.data.remote.dto.*
import com.nhom21.english_learning_app.domain.model.*

internal fun GrammarLessonSummaryDto.toDomain() = GrammarLessonSummary(id, levelId, title, orderIndex, bestScorePercent)
internal fun PaginatedData<GrammarLessonSummaryDto>.toGrammarPage() = GrammarLessonPage(
    items.map { it.toDomain() }, total, page, limit, totalPages,
)
internal fun GrammarLessonDetailDto.toDomain() = GrammarLessonDetail(
    id, levelId, title, explanation, example, practiceQuestionCount, quizQuestionCount, bestScorePercent,
)
internal fun GrammarModeDto.toDomain(): GrammarMode = when (this) {
    GrammarModeDto.PRACTICE -> GrammarMode.PRACTICE
    GrammarModeDto.QUIZ -> GrammarMode.QUIZ
}
internal fun GrammarMode.toDto(): GrammarModeDto = when (this) {
    GrammarMode.PRACTICE -> GrammarModeDto.PRACTICE
    GrammarMode.QUIZ -> GrammarModeDto.QUIZ
}
internal fun GrammarQuizDto.toDomain() = GrammarQuestionSet(
    grammarLessonId, mode.toDomain(), totalQuestions, questions.map { it.toDomain() },
)
internal fun GrammarQuizSubmission.toDto(): SubmitGrammarQuizRequest {
    require(answers.all { it.answer is Answer.MultipleChoice || it.answer is Answer.SentenceCorrection ||
        it.answer is Answer.SentenceCompletion || it.answer is Answer.FillBlank }) {
        "Unsupported Grammar answer type"
    }
    return SubmitGrammarQuizRequest(grammarLessonId, answers.map { it.toDto() })
}

// QuizResultDto.toDomain and QuestionResultDto.toDomain are shared existing mappers.
