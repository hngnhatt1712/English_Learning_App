package com.nhom21.english_learning_app.features.grammar.practice

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.features.grammar.components.GrammarAnswerDraft

internal sealed interface GrammarPracticeUiState {
    data object Loading : GrammarPracticeUiState
    data object Empty : GrammarPracticeUiState
    data class LoadError(val type: ApiErrorType) : GrammarPracticeUiState
    data class Playing(
        val questions: List<Question>,
        val index: Int = 0,
        val draft: GrammarAnswerDraft = GrammarAnswerDraft(questions[index].id),
        val phase: PracticeQuestionPhase = PracticeQuestionPhase.Ready(),
    ) : GrammarPracticeUiState {
        val question get() = questions[index]
    }
    data class Completed(val total: Int) : GrammarPracticeUiState
}

internal sealed interface PracticeQuestionPhase {
    data class Ready(val error: ApiErrorType? = null) : PracticeQuestionPhase
    data object Checking : PracticeQuestionPhase
    data class Feedback(val result: QuestionResult) : PracticeQuestionPhase
}
