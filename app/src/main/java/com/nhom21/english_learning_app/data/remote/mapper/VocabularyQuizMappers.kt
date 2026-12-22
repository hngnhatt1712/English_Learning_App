package com.nhom21.english_learning_app.data.remote.mapper

import com.nhom21.english_learning_app.data.remote.dto.*
import com.nhom21.english_learning_app.domain.model.*

internal fun VocabularyQuizDto.toDomain() = VocabularyQuiz(topicId, totalQuestions, questions.map { it.toDomain() })
internal fun QuizAnswer.toDto() = SubmitRoundAnswer(questionId, answer.toDto())
internal fun QuizResultDto.toDomain() = QuizResult(
    quizAttemptId, kind.toDomain(), totalQuestions, correctCount, scorePercent, passed, results.map { it.toDomain() },
    Streak(streak.current, streak.lastLearningDate, streak.learnedToday), completedAt,
)

internal fun QuizKindDto.toDomain(): QuizKind = when (this) {
    QuizKindDto.VOCABULARY_QUIZ -> QuizKind.VOCABULARY_QUIZ
    QuizKindDto.GRAMMAR_QUIZ -> QuizKind.GRAMMAR_QUIZ
    QuizKindDto.UNKNOWN -> QuizKind.UNKNOWN
}
