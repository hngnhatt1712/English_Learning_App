package com.nhom21.english_learning_app.features.auth

import com.nhom21.english_learning_app.R
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.startRetryCountdown
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.domain.usecase.GetLevelsUseCase
import com.nhom21.english_learning_app.domain.usecase.SelectLevelUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

sealed interface SelectLevelEvent {
    data class SelectionSaved(val levelId: String) : SelectLevelEvent
}

@HiltViewModel
class SelectLevelViewModel @Inject constructor(
    private val getLevels: GetLevelsUseCase,
    private val selectLevel: SelectLevelUseCase
) : ViewModel() {
    private val _uiState = MutableStateFlow(SelectLevelUiState())
    val uiState = _uiState.asStateFlow()

    private val eventChannel = Channel<SelectLevelEvent>(Channel.BUFFERED)
    val events = eventChannel.receiveAsFlow()

    init {
        loadLevels()
    }

    fun loadLevels() {
        val current = _uiState.value
        if (current.isLoading || current.isSubmitting || current.isSelectionSaved || current.retrySeconds > 0L) return
        _uiState.update { it.copy(isLoading = true, errorMessage = null, errorType = null, isLoadError = false, responseError = null) }
        viewModelScope.launch {
            when (val result = getLevels()) {
                is ApiResult.Success -> _uiState.update { state ->
                    state.copy(
                        levels = result.data,
                        selectedLevelId = state.selectedLevelId?.takeIf { id -> result.data.any { it.id == id } },
                        isLoading = false
                    )
                }
                is ApiResult.Failure -> showFailure(result.error, isLoadError = true)
            }
        }
    }

    fun onLevelSelect(levelId: String) {
        val current = _uiState.value
        if (current.isLoading || current.isSubmitting || current.isSelectionSaved || current.levels.none { it.id == levelId }) return
        _uiState.update { it.copy(selectedLevelId = levelId, errorMessage = null, errorType = null, isLoadError = false) }
    }

    fun onContinueClick() {
        val current = _uiState.value
        if (!current.canContinue) return
        val levelId = current.selectedLevelId ?: return
        // Set synchronously before launching, including when the dispatcher is busy.
        _uiState.update { it.copy(isSubmitting = true, errorMessage = null, errorType = null, isLoadError = false, responseError = null) }
        viewModelScope.launch {
            when (val result = selectLevel(levelId)) {
                is ApiResult.Success -> {
                    val confirmedId = result.data.level?.id
                    if (confirmedId == levelId) {
                        _uiState.update { it.copy(isSubmitting = false, isSelectionSaved = true, selectedLevelId = confirmedId) }
                        eventChannel.send(SelectLevelEvent.SelectionSaved(confirmedId))
                    } else {
                        _uiState.update { it.copy(isSubmitting = false, errorType = ApiErrorType.UNKNOWN, errorMessage = ERROR_CONFIRMATION) }
                    }
                }
                is ApiResult.Failure -> showFailure(result.error, isLoadError = false)
            }
        }
    }

    fun onRetry() {
        val current = _uiState.value
        if (current.isLoadError || current.levels.isEmpty() || current.errorType == ApiErrorType.NOT_FOUND) {
            loadLevels()
        } else {
            onContinueClick()
        }
    }

    private fun showFailure(failure: ApiFailure, isLoadError: Boolean) {
        val mapped = ErrorMapper.map(failure)
        viewModelScope.startRetryCountdown(mapped) { seconds ->
            _uiState.update { it.copy(retrySeconds = seconds) }
        }
        _uiState.update {
            it.copy(
                isLoading = false, isSubmitting = false, errorType = failure.type,
                errorMessage = errorMessage(failure.type), isLoadError = isLoadError, responseError = mapped,
            )
        }
    }

    private fun errorMessage(type: ApiErrorType): Int = when (type) {
        ApiErrorType.UNAUTHORIZED -> R.string.state_error_session
        ApiErrorType.LEVEL_LOCKED -> R.string.auth_level_choose_another
        ApiErrorType.FORBIDDEN -> R.string.auth_level_forbidden
        ApiErrorType.NOT_FOUND -> R.string.auth_level_missing
        ApiErrorType.VALIDATION_ERROR -> R.string.auth_level_invalid
        ApiErrorType.NETWORK -> R.string.state_error_connection
        else -> R.string.state_error_general
    }

    private companion object {
        val ERROR_CONFIRMATION = R.string.auth_level_confirmation
    }
}
