package com.nhom21.english_learning_app.domain.model

data class Progress(
    val totalStars: Int,
    val maxStars: Int,
    val levels: List<LevelProgress>,
    val vocabulary: VocabularyStatistics,
    val grammar: GrammarStatistics,
    val recentQuizzes: List<RecentQuiz>,
)

data class LevelProgress(
    val levelId: String,
    val name: String,
    val status: ContentStatus,
    val stars: Int,
    val maxStars: Int,
    val progressPercent: Double,
    val topicsCompleted: Int,
    val topicsTotal: Int,
    val roundsCompleted: Int,
    val roundsTotal: Int,
    val topics: List<TopicProgress>,
)

data class TopicProgress(
    val topicId: String,
    val name: String,
    val status: ContentStatus,
    val stars: Int,
    val maxStars: Int,
    val roundsCompleted: Int,
    val roundsTotal: Int,
)

data class VocabularyStatistics(
    val learned: Int,
    val inFlashcard: Int,
    val learning: Int,
    val review: Int,
    val mastered: Int,
    val skipped: Int,
    val dueToday: Int,
)

data class GrammarStatistics(
    val lessonsTotal: Int,
    val lessonsAttempted: Int,
    val averageBestScorePercent: Double?,
)

data class RecentQuiz(
    val id: String,
    val kind: QuizKind,
    val title: String,
    val scorePercent: Double,
    val correctCount: Int,
    val totalQuestions: Int,
    val completedAt: String,
)
