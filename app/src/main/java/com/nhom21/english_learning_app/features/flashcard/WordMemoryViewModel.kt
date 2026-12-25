package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.navigation.WordMemoryPage
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.vietnamDay
import com.nhom21.english_learning_app.domain.usecase.GetWordMemoryUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

internal sealed interface WordMemoryContent {
    data object Loading : WordMemoryContent
    data class Ready(val details: WordMemoryDetails) : WordMemoryContent

    /** [owner] is the login session that was told so. Null when no request was made because the ID is unusable. */
    data class NotFound(val owner: String?) : WordMemoryContent
    data class Error(val type: ApiErrorType) : WordMemoryContent
}

internal data class WordMemoryUiState(
    val content: WordMemoryContent = WordMemoryContent.Loading,
    /** The content on screen stays, because it is only one day old. */
    val refreshError: ApiErrorType? = null,
)

@HiltViewModel
internal class WordMemoryViewModel internal constructor(
    saved: SavedStateHandle,
    tokens: TokenManager,
    private val getWordMemory: GetWordMemoryUseCase,
    private val now: () -> Long,
) : FlashcardSessionViewModel(tokens) {
    @Inject constructor(saved: SavedStateHandle, tokens: TokenManager, getWordMemory: GetWordMemoryUseCase) :
        this(saved, tokens, getWordMemory, System::currentTimeMillis)

    private val vocabularyId = saved.get<String>(WordMemoryPage::vocabularyId.name)?.takeIf(::isUuid)
    private val mutable = MutableStateFlow(initialState())
    val uiState = mutable.asStateFlow()
    private var request: Job? = null

    /** Vietnamese days: the word is remembered less on the next one, even without a review. */
    private var requestedDay: Long? = null
    private var loadedDay: Long? = null

    init {
        if (vocabularyId != null) observeSession(reset = {
            request?.cancel()
            loadedDay = null
            mutable.value = initialState()
        }, load = ::load)
    }

    fun onResume() {
        if (loadedDay != vietnamDay(now()) || mutable.value.refreshError != null) load()
    }

    fun load() {
        val owner = session ?: return
        val id = vocabularyId ?: return
        val today = vietnamDay(now())
        if (request?.isActive == true && requestedDay == today) return
        request?.cancel()
        requestedDay = today
        val epoch = generation
        mutable.update {
            WordMemoryUiState(if (it.content is WordMemoryContent.Ready) it.content else WordMemoryContent.Loading)
        }
        request = viewModelScope.launch {
            val result = getWordMemory(owner, id)
            if (!current(owner, epoch)) return@launch
            when (result) {
                is ApiResult.Success -> {
                    loadedDay = today
                    mutable.value = WordMemoryUiState(WordMemoryContent.Ready(result.data.toDetails()))
                }
                is ApiResult.Failure -> {
                    val type = result.error.type
                    if (type == ApiErrorType.NOT_FOUND) loadedDay = today
                    mutable.update {
                        when {
                            type == ApiErrorType.NOT_FOUND -> WordMemoryUiState(WordMemoryContent.NotFound(owner.generation))
                            it.content is WordMemoryContent.Ready -> it.copy(refreshError = type)
                            else -> WordMemoryUiState(WordMemoryContent.Error(type))
                        }
                    }
                }
            }
        }
    }

    private fun initialState() =
        WordMemoryUiState(if (vocabularyId == null) WordMemoryContent.NotFound(owner = null) else WordMemoryContent.Loading)
}

/** The server answers 422 to anything else, which a retry can never fix. */
private fun isUuid(value: String): Boolean = try {
    UUID.fromString(value).toString().equals(value, ignoreCase = true)
} catch (_: IllegalArgumentException) {
    false
}
