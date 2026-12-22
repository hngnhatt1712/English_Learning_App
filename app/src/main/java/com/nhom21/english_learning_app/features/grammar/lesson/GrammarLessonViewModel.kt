package com.nhom21.english_learning_app.features.grammar.lesson

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.navigation.GrammarLessonDetails
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.usecase.GetGrammarLessonUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

@HiltViewModel
internal class GrammarLessonViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    private val getGrammarLesson: GetGrammarLessonUseCase,
    private val tokens: TokenManager,
) : ViewModel() {
    private val lessonId = checkNotNull(savedStateHandle.get<String>(GrammarLessonDetails::lessonId.name))
    private val mutableState = MutableStateFlow(GrammarLessonUiState(lessonId))
    val uiState = mutableState.asStateFlow()

    private var session: SessionSnapshot? = null
    private var request: Job? = null

    init {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChanged { previous, next ->
                previous?.generation == next?.generation && previous?.accessToken == next?.accessToken
            }.collect { owner ->
                request?.cancel()
                session = owner
                mutableState.value = GrammarLessonUiState(lessonId)
                if (owner != null) loadLesson(owner)
            }
        }
    }

    fun retry() {
        val owner = session ?: return
        if (mutableState.value.content is GrammarLessonContent.Error) loadLesson(owner)
    }

    fun nextStep(expected: GrammarLessonStep) = moveStep(expected, 1)

    fun previousStep(expected: GrammarLessonStep) = moveStep(expected, -1)

    private fun moveStep(expected: GrammarLessonStep, direction: Int) {
        val state = mutableState.value
        val current = state.content as? GrammarLessonContent.Ready ?: return
        if (current.step != expected) return
        val step = GrammarLessonStep.entries.getOrNull(current.step.ordinal + direction) ?: return
        mutableState.value = state.copy(content = current.copy(step = step))
    }

    private fun loadLesson(owner: SessionSnapshot) {
        mutableState.value = GrammarLessonUiState(lessonId)
        request = viewModelScope.launch {
            val result = getGrammarLesson(owner, lessonId)
            if (!tokens.isCurrent(owner)) return@launch
            currentCoroutineContext().ensureActive()
            val content = when (result) {
                is ApiResult.Success -> if (result.data.id == lessonId) {
                    GrammarLessonContent.Ready(result.data)
                } else {
                    GrammarLessonContent.Error(ApiErrorType.UNKNOWN)
                }
                is ApiResult.Failure -> GrammarLessonContent.Error(result.error.type)
            }
            mutableState.value = GrammarLessonUiState(lessonId, content)
        }
    }
}
