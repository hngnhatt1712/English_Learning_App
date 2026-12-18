package com.nhom21.english_learning_app.features.progress

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.Progress
import com.nhom21.english_learning_app.domain.usecase.GetProgressUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

internal enum class ProgressTab { OVERVIEW, PRACTICE, HISTORY }

internal data class ProgressUiState(
    val ownerGeneration: String? = null,
    val progress: Progress? = null,
    val isLoading: Boolean = true,
    val error: ApiErrorType? = null,
    val tab: ProgressTab = ProgressTab.OVERVIEW,
    val expandedLevels: Set<String>? = null,
) {
    fun visibleLevels(preferredId: String?): Set<String> {
        val levels = progress?.levels.orEmpty()
        val default = levels.firstOrNull { it.levelId == preferredId }
            ?: levels.firstOrNull { it.topics.isNotEmpty() }
        return expandedLevels ?: setOfNotNull(default?.levelId)
    }
}

@HiltViewModel
internal class ProgressViewModel(
    private val getProgress: GetProgressUseCase,
    sessions: Flow<SessionSnapshot?>,
    private val isCurrent: suspend (SessionSnapshot) -> Boolean,
) : ViewModel() {
    @Inject constructor(getProgress: GetProgressUseCase, tokens: TokenManager) : this(
        getProgress,
        tokens.registration.map { it.session },
        { tokens.isCurrent(it) },
    )

    private val state = MutableStateFlow(ProgressUiState())
    val uiState = state.asStateFlow()
    private var owner: SessionSnapshot? = null
    private var request: Job? = null
    private var reviewRefreshPending = false

    init {
        viewModelScope.launch {
            sessions.distinctUntilChangedBy { it?.generation to it?.accessToken }.collect { session ->
                request?.cancel()
                request = null
                reviewRefreshPending = false
                owner = session
                state.value = ProgressUiState(ownerGeneration = session?.generation)
                if (session != null) refresh()
            }
        }
    }

    fun refresh() {
        val session = owner ?: return
        if (request?.isActive == true) return
        state.update { it.copy(isLoading = true, error = null) }
        request = viewModelScope.launch {
            do {
                reviewRefreshPending = false
                val result = getProgress(session)
                currentCoroutineContext().ensureActive()
                if (owner !== session || !isCurrent(session)) return@launch
                if (!reviewRefreshPending) {
                    state.update {
                        when (result) {
                            is ApiResult.Success -> it.copy(progress = result.data, isLoading = false)
                            is ApiResult.Failure -> it.copy(error = result.error.type, isLoading = false)
                        }
                    }
                }
            } while (reviewRefreshPending)
        }
    }

    fun refreshAfterReview() {
        if (request?.isActive == true) {
            reviewRefreshPending = true
        } else {
            refresh()
        }
    }

    fun selectTab(tab: ProgressTab) {
        state.update { it.copy(tab = tab) }
    }

    fun toggleLevel(id: String, preferredId: String?) {
        state.update {
            val expanded = it.visibleLevels(preferredId)
            it.copy(expandedLevels = if (id in expanded) expanded - id else expanded + id)
        }
    }
}
