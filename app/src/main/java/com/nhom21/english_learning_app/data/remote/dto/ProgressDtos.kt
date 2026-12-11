package com.nhom21.english_learning_app.data.remote.dto

import kotlinx.serialization.Serializable

/** Contract §7.9: all fields are required, including nullable statistics. */
@Serializable
data class ProgressDto(
    val totalStars: Int,
    val maxStars: Int,
    val levels: List<ProgressLevelDto>,
    val vocabulary: VocabularyStatsDto,
    val grammar: GrammarStatsDto,
    val recentQuizzes: List<QuizSummaryDto>,
)

@Serializable
data class ProgressLevelDto(
    val levelId: String,
    val name: String,
    val status: String,
    val stars: Int,
    val maxStars: Int,
    val progressPercent: Double,
    val topicsCompleted: Int,
    val topicsTotal: Int,
    val roundsCompleted: Int,
    val roundsTotal: Int,
    val topics: List<ProgressTopicDto>,
)

@Serializable
data class ProgressTopicDto(
    val topicId: String,
    val name: String,
    val status: String,
    val stars: Int,
    val maxStars: Int,
    val roundsCompleted: Int,
    val roundsTotal: Int,
)

@Serializable
data class VocabularyStatsDto(
    val learned: Int,
    val inFlashcard: Int,
    val learning: Int,
    val review: Int,
    val mastered: Int,
    val skipped: Int,
    val dueToday: Int,
)

@Serializable
data class GrammarStatsDto(
    val lessonsTotal: Int,
    val lessonsAttempted: Int,
    val averageBestScorePercent: Double?,
)

@Serializable
data class QuizSummaryDto(
    val id: String,
    val kind: QuizKindDto,
    val title: String,
    val scorePercent: Double,
    val correctCount: Int,
    val totalQuestions: Int,
    val completedAt: String,
)
