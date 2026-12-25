package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import com.nhom21.english_learning_app.domain.model.FlashcardPage
import com.nhom21.english_learning_app.domain.model.FlashcardWord
import com.nhom21.english_learning_app.domain.model.vietnamDay
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class FlashcardTopic(val id: String, val name: String)
data class FlashcardLibraryUiState(
    val words: List<FlashcardWord> = emptyList(),
    val total: Int? = null,
    val query: String = "",
    val topicId: String? = null,
    val topics: List<FlashcardTopic> = emptyList(),
    val topicsLoading: Boolean = false,
    val topicsError: Boolean = false,
    val loading: Boolean = true,
    val appending: Boolean = false,
    val error: ApiErrorType? = null,
    val appendError: ApiErrorType? = null,
    val hasMore: Boolean = false,
    val page: Int = 0,
    val totalPages: Int = 0,
    val refreshing: Boolean = false,
    val refreshError: ApiErrorType? = null,
) {
    // The API's default order keeps each Topic contiguous, then addedAt DESC NULLS LAST / id ASC.
    val groups: Map<String, List<FlashcardWord>> get() = words.groupBy { it.topicId }
    val filtered: Boolean get() = query.isNotBlank() || topicId != null
    val empty: Boolean get() = !loading && !refreshing && error == null && refreshError == null && total == 0 && !filtered
    val noResults: Boolean get() = !loading && !refreshing && error == null && refreshError == null && total == 0 && filtered
}

@HiltViewModel
internal class FlashcardLibraryViewModel internal constructor(
    private val repository: FlashcardRepository,
    tokens: TokenManager,
    private val saved: SavedStateHandle,
    private val now: () -> Long,
) : FlashcardSessionViewModel(tokens) {
    @Inject constructor(repository: FlashcardRepository, tokens: TokenManager, saved: SavedStateHandle) :
        this(repository, tokens, saved, System::currentTimeMillis)

    private val mutable = MutableStateFlow(FlashcardLibraryUiState(
        query = saved["flashcardSearch"] ?: "", topicId = saved["flashcardTopic"],
    ))
    val uiState = mutable.asStateFlow()
    private var request: Job? = null
    private var topicsRequest: Job? = null
    private var queryVersion = 0L
    private enum class Load { INITIAL, REFRESH, APPEND }

    /** Everything that changes the words or their memory levels. Taken when a request starts, so a late answer never looks newer than it is. */
    private data class Freshness(val changes: Long, val day: Long)
    private var changes = 0L
    private val latest get() = Freshness(changes, vietnamDay(now()))
    private var requested: Freshness? = null
    private var loaded: Freshness? = null

    init {
        var first = true
        observeSession(reset = {
            request?.cancel(); topicsRequest?.cancel(); queryVersion++
            loaded = null
            if (!first) { saved["flashcardSearch"] = ""; saved["flashcardTopic"] = null }
            mutable.value = FlashcardLibraryUiState(
                query = if (first) saved["flashcardSearch"] ?: "" else "",
                topicId = if (first) saved["flashcardTopic"] else null,
                loading = session != null,
            )
            first = false
        }, load = { refresh() })
    }

    fun search(value: String) {
        val query = value.take(50)
        val state = mutable.value
        if (query == state.query) return
        saved["flashcardSearch"] = query
        if (query.trim() == state.query.trim()) {
            mutable.value = state.copy(query = query)
            return
        }
        changeQuery(state.copy(query = query), debounce = true)
    }

    fun topic(id: String?) {
        if (id == mutable.value.topicId) return
        saved["flashcardTopic"] = id
        changeQuery(mutable.value.copy(topicId = id), debounce = false)
    }

    fun clearFilters() {
        saved["flashcardSearch"] = ""; saved["flashcardTopic"] = null
        if (!mutable.value.filtered) {
            mutable.update { it.copy(query = "", topicId = null) }
            return
        }
        changeQuery(mutable.value.copy(query = "", topicId = null), debounce = false)
    }

    private fun changeQuery(state: FlashcardLibraryUiState, debounce: Boolean) {
        request?.cancel(); queryVersion++
        loaded = null
        mutable.value = state.copy(words = emptyList(), total = null, loading = true,
            appending = false, refreshing = false, error = null, refreshError = null, appendError = null,
            hasMore = false, page = 0, totalPages = 0)
        fetch(Load.INITIAL, wait = if (debounce) 350 else 0)
    }

    /** A rating that was saved, or may have been. A delayed one must never touch the replacement account's words. */
    fun markReviewed(ownerGeneration: String) = markChanged(ownerGeneration)

    /** The server said that a word of this list is no longer a flashcard. */
    fun markWordGone(ownerGeneration: String) = markChanged(ownerGeneration)

    private fun markChanged(ownerGeneration: String) {
        if (session?.generation == ownerGeneration) changes++
    }

    /** Reads the words again only when they can have changed. Returns whether that was needed. */
    fun onResume(): Boolean {
        if (loaded == latest && mutable.value.refreshError == null) return false
        refresh()
        return true
    }

    fun refresh() {
        if (session == null) return
        val state = mutable.value
        if (request?.isActive == true && (state.loading || state.refreshing) && requested == latest) return
        request?.cancel(); queryVersion++
        val cached = state.total != null
        mutable.value = state.copy(loading = !cached, refreshing = cached, appending = false,
            error = null, refreshError = null, appendError = null)
        fetch(if (cached) Load.REFRESH else Load.INITIAL)
        loadTopics()
    }

    fun append() {
        val state = mutable.value
        if (!state.hasMore || state.loading || state.refreshing || state.appending ||
            state.refreshError != null || request?.isActive == true) return
        if (!mutable.compareAndSet(state, state.copy(appending = true, appendError = null))) return
        fetch(Load.APPEND)
    }

    private fun fetch(mode: Load, wait: Long = 0) {
        val owner = session ?: return
        val epoch = generation
        val version = queryVersion
        val state = mutable.value
        val append = mode == Load.APPEND
        val freshness = latest
        requested = freshness
        request = viewModelScope.launch {
            if (wait > 0) delay(wait)
            val result = when (mode) {
                Load.INITIAL -> readPage(owner, state, 1)
                Load.APPEND -> readPage(owner, state, state.page + 1)
                Load.REFRESH -> readLoadedPages(owner, state)
            }
            if (!current(owner, epoch) || version != queryVersion) return@launch
            when (result) {
                is ApiResult.Success -> {
                    // An appended page is newer than the words above it, so the list stays as old as they are.
                    if (!append) loaded = freshness
                    val data = result.data
                    val items = (if (append) mutable.value.words + data.items else data.items).distinctBy { it.id }
                    mutable.update { it.copy(words = items, total = data.total, loading = false,
                        refreshing = false, appending = false, error = null, refreshError = null, appendError = null,
                        page = data.page, totalPages = data.totalPages, hasMore = data.page < data.totalPages) }
                }
                is ApiResult.Failure -> mutable.update { it.copy(loading = false, refreshing = false, appending = false,
                    error = result.error.type.takeIf { mode == Load.INITIAL },
                    refreshError = result.error.type.takeIf { mode == Load.REFRESH },
                    appendError = result.error.type.takeIf { append }) }
            }
        }
    }

    private suspend fun readPage(owner: SessionSnapshot, state: FlashcardLibraryUiState, page: Int) =
        repository.library(owner, state.topicId, state.query.trim().ifEmpty { null }, page)

    /** Every page already on screen, as one answer: a refresh never shortens the list or shows half of it. */
    private suspend fun readLoadedPages(owner: SessionSnapshot, state: FlashcardLibraryUiState): ApiResult<FlashcardPage<FlashcardWord>> {
        val pages = FlashcardPageAccumulator<FlashcardWord> { it.id }
        var page = 1
        while (true) {
            val result = readPage(owner, state, page)
            if (result !is ApiResult.Success) return result
            if (!pages.accept(page, result.data)) return ApiResult.Failure(ApiFailure(ApiErrorType.UNKNOWN, ""))
            if (page >= state.page || pages.finished(page)) return ApiResult.Success(result.data.copy(items = pages.items))
            page++
        }
    }

    /** Scan the unfiltered library, not just the visible page, for complete saved-Topic facets. */
    fun loadTopics() {
        if (topicsRequest?.isActive == true) return
        val owner = session ?: return
        val epoch = generation
        mutable.update { it.copy(topicsLoading = true, topicsError = false) }
        topicsRequest = viewModelScope.launch {
            val pages = FlashcardPageAccumulator<FlashcardWord> { it.id }
            for (page in 1..FlashcardPageAccumulator.MAX_PAGES) {
                when (val result = repository.library(owner, null, null, page, 100)) {
                    is ApiResult.Success -> {
                        if (!current(owner, epoch)) return@launch
                        if (!pages.accept(page, result.data)) {
                            mutable.update { it.copy(topicsLoading = false, topicsError = true) }
                            return@launch
                        }
                        if (pages.finished(page)) break
                    }
                    is ApiResult.Failure -> {
                        if (current(owner, epoch)) mutable.update { it.copy(topicsLoading = false, topicsError = true) }
                        return@launch
                    }
                }
            }
            if (current(owner, epoch)) mutable.update { it.copy(topics = pages.items
                .distinctBy { word -> word.topicId }.map { word -> FlashcardTopic(word.topicId, word.topicName) }, topicsLoading = false) }
        }
    }
}
