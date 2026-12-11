package com.nhom21.english_learning_app.domain.model

data class VocabularyQuiz(val topicId: String, val totalQuestions: Int, val questions: List<Question>)
data class QuizAnswer(val questionId: String, val answer: Answer)
enum class QuizKind { VOCABULARY_QUIZ, GRAMMAR_QUIZ, UNKNOWN }
data class QuizResult(
    val quizAttemptId: String,
    val kind: QuizKind,
    val totalQuestions: Int,
    val correctCount: Int,
    val scorePercent: Double,
    val passed: Boolean,
    val results: List<QuestionResult>,
    val streak: Streak,
    val completedAt: String,
)
