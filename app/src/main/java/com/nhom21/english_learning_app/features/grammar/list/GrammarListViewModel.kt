package com.nhom21.english_learning_app.features.grammar.list

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.navigation.GrammarCatalog
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.GrammarLessonSummary
import com.nhom21.english_learning_app.domain.usecase.GetGrammarListUseCase
import com.nhom21.english_learning_app.domain.usecase.GetLevelsUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

@HiltViewModel
internal class GrammarListViewModel @Inject constructor(
    savedStateHandle: SavedStateHandle,
    private val getGrammarList: GetGrammarListUseCase,
    private val getLevels: GetLevelsUseCase,
    private val tokens: TokenManager,
) : ViewModel() {
    private val mode = checkNotNull(savedStateHandle.get<GrammarListMode>(GrammarCatalog::mode.name))
    private val mutableState = MutableStateFlow(GrammarListUiState(mode))
    val uiState = mutableState.asStateFlow()

    private var session: SessionSnapshot? = null
    private var lessonRequest: Job? = null
    private var levelRequest: Job? = null
    private var quizDirty = false

    init {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChanged { previous, next ->
                previous?.generation == next?.generation && previous?.accessToken == next?.accessToken
            }.collect { owner ->
                lessonRequest?.cancel()
                levelRequest?.cancel()
                session = owner
                quizDirty = false
                mutableState.value = GrammarListUiState(mode)
                if (owner != null) {
                    loadLessons(owner, levelId = null)
                    loadLevels()
                }
            }
        }
    }

    fun selectLevel(levelId: String?) {
        val owner = session ?: return
        val state = mutableState.value
        if (state.selectedLevelId == levelId) return
        if (levelId != null && state.levels.none { it.id == levelId && !it.isGrammarLocked }) return
        loadLessons(owner, levelId)
    }

    fun retry() {
        val owner = session ?: return
        val state = mutableState.value
        if (state.refreshError != null) refreshIfNeeded()
        else if (state.content is GrammarListContent.Error) loadLessons(owner, state.selectedLevelId)
    }

    fun markQuizDirty(generation: String) {
        if (mode == GrammarListMode.QUIZ && session?.generation == generation) quizDirty = true
    }

    fun refreshIfNeeded() {
        val owner = session ?: return
        if (!quizDirty || mutableState.value.isRefreshing) return
        loadLessons(owner, mutableState.value.selectedLevelId, preserveContent = true)
    }

    fun loadLevels() {
        val owner = session ?: return
        if (levelRequest?.isActive == true) return
        mutableState.update { it.copy(levelError = false) }
        levelRequest = viewModelScope.launch {
            val result = getLevels()
            if (!tokens.isCurrent(owner)) return@launch
            currentCoroutineContext().ensureActive()
            mutableState.update { state ->
                when (result) {
                    is ApiResult.Success -> state.copy(levels = result.data)
                    is ApiResult.Failure -> state.copy(levelError = true)
                }
            }
        }
    }

    private fun loadLessons(owner: SessionSnapshot, levelId: String?, preserveContent: Boolean = false) {
        lessonRequest?.cancel()
        val previous = mutableState.value.content
        val keepRows = preserveContent && previous is GrammarListContent.Ready
        val refresh = quizDirty
        quizDirty = false
        mutableState.update {
            it.copy(
                selectedLevelId = levelId,
                content = if (keepRows) previous else GrammarListContent.Loading,
                isRefreshing = keepRows,
                refreshError = null,
            )
        }
        lessonRequest = viewModelScope.launch {
            val content = fetchPages(owner, levelId)
            if (!tokens.isCurrent(owner)) return@launch
            currentCoroutineContext().ensureActive()
            val error = (content as? GrammarListContent.Error)?.type
            if (refresh && error != null) quizDirty = true
            mutableState.update {
                it.copy(
                    content = if (keepRows && error != null) previous else content,
                    isRefreshing = false,
                    refreshError = error.takeIf { keepRows },
                )
            }
        }
    }

    private suspend fun fetchPages(owner: SessionSnapshot, levelId: String?): GrammarListContent {
        val lessons = linkedMapOf<String, GrammarLessonSummary>()
        var page = 1
        while (true) {
            currentCoroutineContext().ensureActive()
            when (val result = getGrammarList(owner, levelId, page = page)) {
                is ApiResult.Failure -> return GrammarListContent.Error(result.error.type)
                is ApiResult.Success -> {
                    val data = result.data
                    if (data.page != page) return GrammarListContent.Error(ApiErrorType.UNKNOWN)
                    data.items.forEach { lessons.putIfAbsent(it.id, it) }
                    if (page >= data.totalPages) break
                    page++
                }
            }
        }
        return if (lessons.isEmpty()) GrammarListContent.Empty else GrammarListContent.Ready(lessons.values.toList())
    }
}
