package com.nhom21.english_learning_app.features.grammar.practice

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.navigation.GrammarPracticeGame
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.GrammarMode
import com.nhom21.english_learning_app.domain.usecase.CheckQuestionUseCase
import com.nhom21.english_learning_app.domain.usecase.GetGrammarQuizUseCase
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
internal class GrammarPracticeViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    private val getQuestions: GetGrammarQuizUseCase,
    private val checkQuestion: CheckQuestionUseCase,
    private val tokens: TokenManager,
) : ViewModel() {
    private val lessonId = checkNotNull(savedStateHandle.get<String>(GrammarPracticeGame::lessonId.name))
    private val state = MutableStateFlow<GrammarPracticeUiState>(GrammarPracticeUiState.Loading)
    val uiState = state.asStateFlow()

    private var owner: SessionSnapshot? = null
    private var request: Job? = null
    private var closed = false

    init {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChangedBy { it?.generation }.collect { session ->
                if (closed) return@collect
                request?.cancel()
                owner = session
                state.value = GrammarPracticeUiState.Loading
                if (session != null) load(session)
            }
        }
    }

    fun reload() {
        when (state.value) {
            is GrammarPracticeUiState.LoadError, is GrammarPracticeUiState.Completed,
            GrammarPracticeUiState.Empty -> if (!closed) owner?.let(::load)
            else -> Unit
        }
    }

    fun changeAnswer(draft: GrammarAnswerDraft) {
        val playing = state.value as? GrammarPracticeUiState.Playing ?: return
        if (closed || playing.phase !is PracticeQuestionPhase.Ready || draft.answerFor(playing.question) == null) return
        state.value = playing.copy(draft = draft, phase = PracticeQuestionPhase.Ready())
    }

    fun check(questionId: String) {
        val session = owner ?: return
        val playing = state.value as? GrammarPracticeUiState.Playing ?: return
        if (closed || playing.phase !is PracticeQuestionPhase.Ready || playing.question.id != questionId) return
        val answer = playing.draft.answerForCheck(playing.question) ?: return
        state.value = playing.copy(phase = PracticeQuestionPhase.Checking)
        request = viewModelScope.launch {
            val result = checkQuestion(session, questionId, answer)
            if (!tokens.isCurrent(session)) return@launch
            currentCoroutineContext().ensureActive()
            val phase = when (result) {
                is ApiResult.Failure -> PracticeQuestionPhase.Ready(result.error.type)
                is ApiResult.Success -> if (result.data.questionId == questionId) {
                    PracticeQuestionPhase.Feedback(result.data)
                } else {
                    PracticeQuestionPhase.Ready(ApiErrorType.UNKNOWN)
                }
            }
            state.value = playing.copy(phase = phase)
        }
    }

    fun advance(questionId: String) {
        val playing = state.value as? GrammarPracticeUiState.Playing ?: return
        if (closed || playing.phase !is PracticeQuestionPhase.Feedback || playing.question.id != questionId) return
        val next = playing.index + 1
        state.value = if (next == playing.questions.size) {
            GrammarPracticeUiState.Completed(next)
        } else {
            GrammarPracticeUiState.Playing(playing.questions, next)
        }
    }

    fun close(): Boolean {
        if (closed) return false
        closed = true
        request?.cancel()
        return true
    }

    private fun load(session: SessionSnapshot) {
        state.value = GrammarPracticeUiState.Loading
        request = viewModelScope.launch {
            val result = getQuestions(session, lessonId, GrammarMode.PRACTICE)
            if (!tokens.isCurrent(session)) return@launch
            currentCoroutineContext().ensureActive()
            state.value = when (result) {
                is ApiResult.Failure -> GrammarPracticeUiState.LoadError(result.error.type)
                is ApiResult.Success -> when {
                    !result.data.isPlayableFor(lessonId, GrammarMode.PRACTICE) ->
                        GrammarPracticeUiState.LoadError(ApiErrorType.UNKNOWN)
                    result.data.questions.isEmpty() -> GrammarPracticeUiState.Empty
                    else -> GrammarPracticeUiState.Playing(result.data.questions)
                }
            }
        }
    }
}
