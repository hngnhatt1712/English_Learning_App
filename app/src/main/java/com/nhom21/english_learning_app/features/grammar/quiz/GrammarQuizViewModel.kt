package com.nhom21.english_learning_app.features.grammar.quiz

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.navigation.GrammarQuizGame
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.GrammarMode
import com.nhom21.english_learning_app.domain.model.GrammarQuizSubmission
import com.nhom21.english_learning_app.domain.model.QuizAnswer
import com.nhom21.english_learning_app.domain.model.QuizKind
import com.nhom21.english_learning_app.domain.model.QuizResult
import com.nhom21.english_learning_app.domain.usecase.CheckQuestionUseCase
import com.nhom21.english_learning_app.domain.usecase.GetGrammarQuizUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitGrammarQuizUseCase
import com.nhom21.english_learning_app.features.grammar.components.GrammarAnswerDraft
import com.nhom21.english_learning_app.features.grammar.components.isPlayableFor
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

@HiltViewModel
internal class GrammarQuizViewModel @Inject constructor(
    private val savedState: SavedStateHandle,
    private val getQuestions: GetGrammarQuizUseCase,
    private val checkQuestion: CheckQuestionUseCase,
    private val submitQuiz: SubmitGrammarQuizUseCase,
    private val tokens: TokenManager,
) : ViewModel() {
    private val lessonId = checkNotNull(savedState.get<String>(GrammarQuizGame::lessonId.name))
    private val state = MutableStateFlow<GrammarQuizUiState>(GrammarQuizUiState.Loading)
    val uiState = state.asStateFlow()

    private var owner: SessionSnapshot? = null
    private var request: Job? = null
    private var closed = false
    private var notified = false

    init {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChangedBy { it?.generation }.collect { session ->
                if (closed) return@collect
                request?.cancel()
                owner = session
                notified = false
                if (session == null) {
                    state.value = GrammarQuizUiState.Loading
                } else if (savedState.get<String>(PENDING_OWNER) == session.generation) {
                    state.value = if (savedState.get<Boolean>(CONFIRMED_RESULT) == true) {
                        GrammarQuizUiState.ResultUnavailable
                    } else {
                        GrammarQuizUiState.UnknownOutcome(null)
                    }
                } else {
                    clearSubmissionMarker()
                    load(session)
                }
            }
        }
    }

    fun retryLoad() {
        if (!closed && state.value is GrammarQuizUiState.LoadError) owner?.let(::load)
    }

    fun changeAnswer(draft: GrammarAnswerDraft) {
        val playing = state.value as? GrammarQuizUiState.Playing ?: return
        if (closed || playing.phase !is QuizQuestionPhase.Ready || draft.answerFor(playing.question) == null) return
        state.value = playing.copy(draft = draft, phase = QuizQuestionPhase.Ready())
    }

    fun check(questionId: String) {
        val session = owner ?: return
        val playing = state.value as? GrammarQuizUiState.Playing ?: return
        if (closed || playing.phase !is QuizQuestionPhase.Ready || playing.question.id != questionId) return
        val answer = playing.draft.answerForCheck(playing.question) ?: return
        state.value = playing.copy(phase = QuizQuestionPhase.Checking)
        request = viewModelScope.launch {
            val result = checkQuestion(session, questionId, answer)
            if (!isCurrent(session)) return@launch
            val phase = when (result) {
                is ApiResult.Failure -> QuizQuestionPhase.Ready(result.error.type)
                is ApiResult.Success -> if (result.data.questionId == questionId) {
                    QuizQuestionPhase.Feedback(result.data, QuizAnswer(questionId, answer))
                } else {
                    QuizQuestionPhase.Ready(ApiErrorType.UNKNOWN)
                }
            }
            state.value = playing.copy(phase = phase)
        }
    }

    fun advance(questionId: String) {
        val playing = state.value as? GrammarQuizUiState.Playing ?: return
        val feedback = playing.phase as? QuizQuestionPhase.Feedback ?: return
        if (closed || playing.question.id != questionId) return
        val checked = playing.checked + CheckedGrammarAnswer(feedback.answer, feedback.result.isCorrect)
        val next = playing.index + 1
        state.value = if (next < playing.questions.size) {
            GrammarQuizUiState.Playing(playing.questions, next, checked = checked)
        } else {
            GrammarQuizUiState.ReadyToSubmit(
                PreparedGrammarQuiz(
                    GrammarQuizSubmission(lessonId, checked.map { it.answer }),
                    playing.questions,
                    checked.associate { it.answer.questionId to it.isCorrect },
                ),
            )
        }
    }

    fun submit() {
        val session = owner ?: return
        val prepared = (state.value as? GrammarQuizUiState.ReadyToSubmit)?.prepared ?: return
        if (closed) return
        savedState[PENDING_OWNER] = session.generation
        state.value = GrammarQuizUiState.Submitting
        request = viewModelScope.launch {
            val outcome = submitQuiz(session, prepared.submission)
            if (!isCurrent(session)) return@launch
            state.value = when (outcome) {
                is ApiResult.Success -> {
                    val result = outcome.data
                    if (result.matches(prepared)) {
                        val disagreed = result.results.any {
                            prepared.wasCorrect[it.questionId]?.let { wasCorrect -> wasCorrect != it.isCorrect } == true
                        }
                        savedState[CONFIRMED_RESULT] = true
                        GrammarQuizUiState.Submitted(result, disagreed, prepared.questions, prepared.submission.answers)
                    } else {
                        GrammarQuizUiState.UnknownOutcome(prepared.submission)
                    }
                }
                is ApiResult.Failure -> if (outcome.error.isDefinitiveRejection()) {
                    savedState.remove<String>(PENDING_OWNER)
                    GrammarQuizUiState.Rejected(prepared.submission, outcome.error.type)
                } else {
                    GrammarQuizUiState.UnknownOutcome(prepared.submission)
                }
            }
        }
    }

    fun consumeSubmissionNotification(): String? {
        if (closed || notified || state.value !is GrammarQuizUiState.Submitted) return null
        notified = true
        return owner?.generation
    }

    fun retake() {
        val session = owner ?: return
        if (closed || state.value !is GrammarQuizUiState.Submitted) return
        clearSubmissionMarker()
        notified = false
        load(session)
    }

    fun close(): Boolean {
        if (closed || state.value == GrammarQuizUiState.Submitting) return false
        closed = true
        clearSubmissionMarker()
        request?.cancel()
        return true
    }

    private fun load(session: SessionSnapshot) {
        state.value = GrammarQuizUiState.Loading
        request = viewModelScope.launch {
            val result = getQuestions(session, lessonId, GrammarMode.QUIZ)
            if (!isCurrent(session)) return@launch
            state.value = when (result) {
                is ApiResult.Failure -> GrammarQuizUiState.LoadError(result.error.type)
                is ApiResult.Success -> when {
                    !result.data.isPlayableFor(lessonId, GrammarMode.QUIZ) ->
                        GrammarQuizUiState.LoadError(ApiErrorType.UNKNOWN)
                    result.data.questions.isEmpty() -> GrammarQuizUiState.Empty
                    else -> GrammarQuizUiState.Playing(result.data.questions)
                }
            }
        }
    }

    private suspend fun isCurrent(session: SessionSnapshot): Boolean {
        if (!tokens.isCurrent(session)) return false
        currentCoroutineContext().ensureActive()
        return !closed
    }

    private fun QuizResult.matches(prepared: PreparedGrammarQuiz): Boolean =
        kind == QuizKind.GRAMMAR_QUIZ && quizAttemptId.isNotBlank() &&
            totalQuestions == prepared.questionIds.size && correctCount in 0..totalQuestions &&
            scorePercent in 0.0..100.0 && results.size == totalQuestions &&
            results.mapTo(hashSetOf()) { it.questionId } == prepared.questionIds

    private fun ApiFailure.isDefinitiveRejection(): Boolean = when (httpStatus) {
        401 -> type == ApiErrorType.UNAUTHORIZED
        403 -> type == ApiErrorType.FORBIDDEN || type == ApiErrorType.LEVEL_LOCKED
        404 -> type == ApiErrorType.NOT_FOUND
        422 -> type == ApiErrorType.VALIDATION_ERROR
        else -> false
    }

    private fun clearSubmissionMarker() {
        savedState.remove<String>(PENDING_OWNER)
        savedState.remove<Boolean>(CONFIRMED_RESULT)
    }

    companion object {
        internal const val CONFIRMED_RESULT = "grammarQuizConfirmedResult"
        internal const val PENDING_OWNER = "grammarQuizPendingOwner"
    }
}
