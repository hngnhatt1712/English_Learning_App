package com.nhom21.english_learning_app.data.remote.mapper

import com.nhom21.english_learning_app.data.remote.dto.GrammarStatsDto
import com.nhom21.english_learning_app.data.remote.dto.ProgressDto
import com.nhom21.english_learning_app.data.remote.dto.ProgressLevelDto
import com.nhom21.english_learning_app.data.remote.dto.ProgressTopicDto
import com.nhom21.english_learning_app.data.remote.dto.QuizSummaryDto
import com.nhom21.english_learning_app.data.remote.dto.VocabularyStatsDto
import com.nhom21.english_learning_app.domain.model.ContentStatus
import com.nhom21.english_learning_app.domain.model.GrammarStatistics
import com.nhom21.english_learning_app.domain.model.LevelProgress
import com.nhom21.english_learning_app.domain.model.Progress
import com.nhom21.english_learning_app.domain.model.RecentQuiz
import com.nhom21.english_learning_app.domain.model.TopicProgress
import com.nhom21.english_learning_app.domain.model.VocabularyStatistics

internal fun ProgressDto.toDomain() = Progress(
    totalStars = totalStars,
    maxStars = maxStars,
    levels = levels.map { it.toDomain() },
    vocabulary = vocabulary.toDomain(),
    grammar = grammar.toDomain(),
    recentQuizzes = recentQuizzes.map { it.toDomain() },
)

private fun ProgressLevelDto.toDomain() = LevelProgress(
    levelId = levelId,
    name = name,
    status = ContentStatus.fromRaw(status),
    stars = stars,
    maxStars = maxStars,
    progressPercent = progressPercent,
    topicsCompleted = topicsCompleted,
    topicsTotal = topicsTotal,
    roundsCompleted = roundsCompleted,
    roundsTotal = roundsTotal,
    topics = topics.map { it.toDomain() },
)

private fun ProgressTopicDto.toDomain() = TopicProgress(
    topicId = topicId,
    name = name,
    status = ContentStatus.fromRaw(status),
    stars = stars,
    maxStars = maxStars,
    roundsCompleted = roundsCompleted,
    roundsTotal = roundsTotal,
)

private fun VocabularyStatsDto.toDomain() = VocabularyStatistics(
    learned = learned,
    inFlashcard = inFlashcard,
    learning = learning,
    review = review,
    mastered = mastered,
    skipped = skipped,
    dueToday = dueToday,
)

private fun GrammarStatsDto.toDomain() = GrammarStatistics(
    lessonsTotal = lessonsTotal,
    lessonsAttempted = lessonsAttempted,
    averageBestScorePercent = averageBestScorePercent,
)

private fun QuizSummaryDto.toDomain() = RecentQuiz(
    id = id,
    kind = kind.toDomain(),
    title = title,
    scorePercent = scorePercent,
    correctCount = correctCount,
    totalQuestions = totalQuestions,
    completedAt = completedAt,
)
