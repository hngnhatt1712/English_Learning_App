package com.nhom21.english_learning_app.features.practice

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.UiError
import com.nhom21.english_learning_app.features.home.HomeUiState

/** A projection of the shared MainGraph Home snapshot, never a second counter. */
data class PracticeHubUiState(
    val reviewCount: Int? = null,
    val isLoading: Boolean = true,
    val error: ApiErrorType? = null,
    val uiError: UiError? = null,
) {
    val hasDueWords: Boolean get() = reviewCount != null && reviewCount > 0
    val isStale: Boolean get() = reviewCount != null && (isLoading || error != null)

    companion object {
        fun from(home: HomeUiState) = PracticeHubUiState(
            reviewCount = home.reviewCount.takeIf { home.hasLoadedData },
            isLoading = home.isLoading,
            error = home.refreshError,
            uiError = home.refreshUiError,
        )
    }
}
