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

    init {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChanged { previous, next ->
                previous?.generation == next?.generation && previous?.accessToken == next?.accessToken
            }.collect { owner ->
                lessonRequest?.cancel()
                levelRequest?.cancel()
                session = owner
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
        if (state.content is GrammarListContent.Error) loadLessons(owner, state.selectedLevelId)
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

    private fun loadLessons(owner: SessionSnapshot, levelId: String?) {
        lessonRequest?.cancel()
        mutableState.update { it.copy(selectedLevelId = levelId, content = GrammarListContent.Loading) }
        lessonRequest = viewModelScope.launch {
            val content = fetchPages(owner, levelId)
            if (!tokens.isCurrent(owner)) return@launch
            currentCoroutineContext().ensureActive()
            mutableState.update { it.copy(content = content) }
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
