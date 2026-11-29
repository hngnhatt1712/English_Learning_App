package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.MatchingItem
import com.nhom21.english_learning_app.domain.model.MatchingPair
import com.nhom21.english_learning_app.domain.model.RoundResult

internal sealed interface Round3UiState : RoundUiState {
    data object Exited : Round3UiState
    data object Loading : Round3UiState
    data object LoadError : Round3UiState
    data class Submitting(val error: ApiErrorType? = null) : Round3UiState
    data class RepairIntro(val total: Int) : Round3UiState

    data class Completed(
        val result: RoundResult,
        val resultId: Long,
        val repairedCount: Int = 0,
        val repairTotal: Int = 0,
    ) : Round3UiState

    data class Question(
        val question: MatchingQuestion,
        val number: Int,
        val questionCount: Int,
        val totalQuestions: Int,
        val savedStars: Int,
        val selectedLeftId: String? = null,
        val selectedRightId: String? = null,
        val pendingPair: MatchingPair? = null,
        val feedback: MatchingFeedback? = null,
        val checkError: ApiErrorType? = null,
        val pairs: List<MatchingPair> = emptyList(),
        val attempts: List<MatchingPair> = emptyList(),
        val completedPairsBefore: Int = 0,
        val isRepair: Boolean = false,
        val notice: MatchingNotice? = null,
    ) : Round3UiState {
        val canContinue: Boolean get() = pairs.size == question.left.size && pendingPair == null
    }
}

internal data class MatchingQuestion(
    val id: String,
    val prompt: String,
    val left: List<MatchingItem>,
    val right: List<MatchingItem>,
)

internal data class MatchingFeedback(val id: Long, val pair: MatchingPair, val isCorrect: Boolean)

internal enum class MatchingNoticeKind { WrongPair, Network }

/** Consumption survives recomposition and screen recreation within this ViewModel. */
internal data class MatchingNotice(val id: Long, val kind: MatchingNoticeKind, val consumed: Boolean = false)
