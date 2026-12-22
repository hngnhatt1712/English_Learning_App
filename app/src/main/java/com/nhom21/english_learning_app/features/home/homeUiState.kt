package com.nhom21.english_learning_app.features.home

import com.nhom21.english_learning_app.core.navigation.LessonFocusTarget
import com.nhom21.english_learning_app.core.navigation.MainTab
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.UiError

typealias HomeTab = MainTab

data class HomeProgressSummary(val generation: String, val levelId: String?, val streak: Int?)

data class HomeLevelProgress(val name: String, val stars: Int, val maxStars: Int)

data class HomeUiState(
    val ownerGeneration: String? = null,
    val username: String = "",
    val currentStreak: Int = 0,
    val learnedToday: Boolean = false,
    val level: HomeLevelProgress? = null,
    val currentTopicName: String? = null,
    val isNewTopic: Boolean? = null,
    val lessonTarget: LessonFocusTarget? = null,
    val currentRound: Int = 0,
    val totalRounds: Int = 0,
    val progressPercent: Float = 0f,
    val flashcardCount: Int = 0,
    val reviewCount: Int = 0,
    val isLoading: Boolean = true,
    val refreshError: ApiErrorType? = null,
    val refreshErrorId: Long = 0,
    val hasLoadedData: Boolean = false,
    val progressSummary: HomeProgressSummary? = null,
    val refreshUiError: UiError? = null,
) {
    val canOpenReview: Boolean get() = hasLoadedData && reviewCount > 0
}
