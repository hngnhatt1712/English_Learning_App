package com.nhom21.english_learning_app.features.grammar.quiz

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.GrammarQuizSubmission
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.domain.model.QuizAnswer
import com.nhom21.english_learning_app.domain.model.QuizResult
import com.nhom21.english_learning_app.features.grammar.components.GrammarAnswerDraft

internal sealed interface GrammarQuizUiState {
    data object Loading : GrammarQuizUiState
    data object Empty : GrammarQuizUiState
    data class LoadError(val error: ApiErrorType) : GrammarQuizUiState
    data class Playing(
        val questions: List<Question>,
        val index: Int = 0,
        val draft: GrammarAnswerDraft = GrammarAnswerDraft(questions[index].id),
        val checked: List<CheckedGrammarAnswer> = emptyList(),
        val phase: QuizQuestionPhase = QuizQuestionPhase.Ready(),
    ) : GrammarQuizUiState {
        val question get() = questions[index]
    }
    data class ReadyToSubmit(val prepared: PreparedGrammarQuiz) : GrammarQuizUiState
    data object Submitting : GrammarQuizUiState
    data class Rejected(val submission: GrammarQuizSubmission, val error: ApiErrorType) : GrammarQuizUiState
    data class UnknownOutcome(val submission: GrammarQuizSubmission?) : GrammarQuizUiState
    data object ResultUnavailable : GrammarQuizUiState
    data class Submitted(
        val result: QuizResult,
        val feedbackDisagreed: Boolean,
        val questions: List<Question>,
        val answers: List<QuizAnswer>,
    ) : GrammarQuizUiState
}

internal sealed interface QuizQuestionPhase {
    data class Ready(val error: ApiErrorType? = null) : QuizQuestionPhase
    data object Checking : QuizQuestionPhase
    data class Feedback(val result: QuestionResult, val answer: QuizAnswer) : QuizQuestionPhase
}

internal data class CheckedGrammarAnswer(val answer: QuizAnswer, val isCorrect: Boolean)

internal data class PreparedGrammarQuiz(
    val submission: GrammarQuizSubmission,
    val questions: List<Question>,
    val wasCorrect: Map<String, Boolean>,
) {
    val questionIds = questions.mapTo(linkedSetOf()) { it.id }
}
