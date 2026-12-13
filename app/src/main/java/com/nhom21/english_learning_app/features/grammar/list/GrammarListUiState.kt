package com.nhom21.english_learning_app.features.grammar.list

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.ContentStatus
import com.nhom21.english_learning_app.domain.model.GrammarLessonSummary
import com.nhom21.english_learning_app.domain.model.Level
import kotlinx.serialization.Serializable

@Serializable
enum class GrammarListMode { LESSON, QUIZ }

internal data class GrammarListUiState(
    val mode: GrammarListMode,
    val selectedLevelId: String? = null,
    val levels: List<Level> = emptyList(),
    val levelError: Boolean = false,
    val content: GrammarListContent = GrammarListContent.Loading,
    val refreshError: ApiErrorType? = null,
    val isRefreshing: Boolean = false,
)

internal sealed interface GrammarListContent {
    data object Loading : GrammarListContent
    data object Empty : GrammarListContent
    data class Ready(val lessons: List<GrammarLessonSummary>) : GrammarListContent
    data class Error(val type: ApiErrorType) : GrammarListContent
}

internal val Level.isGrammarLocked: Boolean
    get() = status == ContentStatus.LOCKED
