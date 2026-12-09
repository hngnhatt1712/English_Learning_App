package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.RoundResult

/**
 * Presentation state for the mixed-question final review.
 *
 * Question states retain their existing selection, input, feedback and repair fields.
 * Scores, stars and unlocks come from the submitted server result.
 */
internal sealed interface Round5UiState : RoundUiState {
    data object Loading : Round5UiState
    data object Empty : Round5UiState
    data object Locked : Round5UiState
    data object Exited : Round5UiState

    data class Error(val reason: RoundMessage = RoundMessage.LoadFailed) : Round5UiState

    sealed interface Question : Round5UiState {
        val isRepair: Boolean

        data class Choice(val state: Round2UiState.Question) : Question {
            override val isRepair: Boolean get() = state.repair != null
        }

        data class Matching(val state: Round3UiState.Question) : Question {
            override val isRepair: Boolean get() = state.isRepair
        }

        data class Application(val state: Round4UiState.Question) : Question {
            override val isRepair: Boolean get() = state.repair != null
        }
    }

    data class Submitting(val error: ApiErrorType? = null) : Round5UiState

    data class RepairIntro(val total: Int) : Round5UiState
    data object InvalidRepairContent : Round5UiState

    /** Retain the original result while repair changes only the repaired-item counts. */
    data class Completed(
        val result: RoundResult,
        val resultId: Long,
        val repairedCount: Int = 0,
        val repairTotal: Int = 0,
        val previousStreak: Int? = null,
    ) : Round5UiState
}
