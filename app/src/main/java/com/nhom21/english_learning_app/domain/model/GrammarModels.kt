package com.nhom21.english_learning_app.domain.model

enum class GrammarMode { PRACTICE, QUIZ }

data class GrammarLessonSummary(
    val id: String, val levelId: String, val title: String,
    val orderIndex: Int, val bestScorePercent: Double?,
)

data class GrammarLessonPage(
    val items: List<GrammarLessonSummary>, val total: Int,
    val page: Int, val limit: Int, val totalPages: Int,
)

data class GrammarLessonDetail(
    val id: String, val levelId: String, val title: String,
    val explanation: String, val example: String,
    val practiceQuestionCount: Int, val quizQuestionCount: Int,
    val bestScorePercent: Double?,
)

data class GrammarQuestionSet(
    val grammarLessonId: String, val mode: GrammarMode,
    val totalQuestions: Int, val questions: List<Question>,
)

/** Only supplied answers are sent. Omission and an explicitly empty text differ. */
data class GrammarQuizSubmission(val grammarLessonId: String, val answers: List<QuizAnswer>)
