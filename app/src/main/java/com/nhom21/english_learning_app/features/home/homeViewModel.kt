package com.nhom21.english_learning_app.features.home

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.core.ui.components.topicProgressFraction
import com.nhom21.english_learning_app.data.repository.HomeRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * ViewModel quản lý dữ liệu và hành động trên màn hình Home (HomeScreen).
 */
@HiltViewModel
class HomeViewModel private constructor(
    private val homeRepository: HomeRepository,
    private val sessions: Flow<SessionSnapshot?>?,
    private val isCurrentSession: suspend (SessionSnapshot) -> Boolean,
) : ViewModel() {
    @Inject constructor(homeRepository: HomeRepository, tokenManager: TokenManager) : this(
        homeRepository,
        tokenManager.registration.map { it.session }.distinctUntilChangedBy { it?.generation },
        { tokenManager.isCurrent(it) },
    )

    /** Keeps the existing repository-only JVM test seam; production uses the session-bound constructor. */
    internal constructor(homeRepository: HomeRepository) : this(homeRepository, null, { true })

    private fun emptyState() = HomeUiState(
        currentStreak = 0, learnedToday = false, levelName = "", currentTopicName = "",
        topicOrder = 0, totalRounds = 0, flashcardCount = 0, reviewCount = 0, hasPracticeNotification = false,
    )
    private val _uiState = MutableStateFlow(emptyState())
    val uiState: StateFlow<HomeUiState> = _uiState.asStateFlow()
    private var loading = false
    private var visible = false
    private var progressVersion = 0L
    private var loadedProgressVersion = 0L
    private var mainVisible = false
    private var mainResumed = false
    private var activeSession: SessionSnapshot? = null
    private var requestId = 0L
    private var requestJob: Job? = null
    private var explicitRefreshPending = false
    private var loadingProgressVersion = 0L

    init {
        if (sessions == null) fetchHomeData()
        else viewModelScope.launch {
            sessions.collect { session ->
                // Generation changes even when the JWT text happens to be identical.
                activeSession = session
                requestId++
                requestJob?.cancel()
                loading = false
                explicitRefreshPending = false
                progressVersion = 0
                loadedProgressVersion = 0
                _uiState.value = emptyState()
                if (session != null) fetchHomeData()
            }
        }
    }

    /**
     * Tải dữ liệu dashboard tổng quan từ backend GET /api/v1/home
     */
    fun fetchHomeData() {
        if (loading) return
        val session = activeSession
        if (sessions != null && session == null) return
        loading = true
        val id = ++requestId
        val requestVersion = progressVersion
        loadingProgressVersion = requestVersion
        _uiState.update { it.copy(isLoading = true, errorMessage = null, refreshError = null) }

        requestJob = viewModelScope.launch {
            var succeeded = false
            try {
                val result = homeRepository.getHomeData()
                if (session != null && !isCurrentSession(session)) return@launch
                if (id != requestId) return@launch
                when (result) {
                    is ApiResult.Success -> {
                        val data = result.data
                        val currentTopic = data.currentTopic
                        val level = data.level
                        val streak = data.streak

                        val totalRoundsCount = currentTopic?.roundsTotal ?: 0
                        val currentRoundNum = currentTopic?.round?.roundNumber ?: 0
                        // Home returns the first incomplete round, so the preceding rounds are complete.
                        val completedRounds = currentRoundNum.coerceAtLeast(1) - 1
                        val progress = currentTopic?.progressPercent?.div(100f)
                            ?: topicProgressFraction(completedRounds, totalRoundsCount)

                        _uiState.update {
                            it.copy(
                                isLoading = false,
                                username = data.username.ifBlank { "User" },
                                levelName = level?.name ?: "",
                                totalStars = data.totalStars,
                                maxStars = data.maxStars,
                                currentStreak = streak?.current ?: 0,
                                learnedToday = streak?.learnedToday ?: false,
                                currentTopicName = currentTopic?.name ?: "",
                                topicOrder = currentTopic?.topicOrder ?: 0,
                                currentRound = currentRoundNum,
                                totalRounds = totalRoundsCount,
                                progressPercent = progress,
                                flashcardCount = data.flashcardCount,
                                reviewCount = data.reviewCount,
                                hasPracticeNotification = (data.reviewCount) > 0,
                                errorMessage = null,
                                refreshError = null,
                                hasLoadedData = true,
                                progressSummary = session?.let { owner ->
                                    HomeProgressSummary(owner.generation, level?.id, streak?.current)
                                },
                            )
                        }
                        loadedProgressVersion = requestVersion
                        succeeded = true
                    }

                    is ApiResult.Failure -> {
                        // Keep the last server snapshot on refresh failure.
                        _uiState.update {
                            it.copy(
                                isLoading = false,
                                refreshError = result.error.type,
                                refreshErrorId = it.refreshErrorId + 1,
                            )
                        }
                    }
                }
            } finally {
                // A cancelled response from the previous login must not clear the new request's state.
                if (id == requestId) {
                    loading = false
                    _uiState.update { it.copy(isLoading = false) }
                    val pending = explicitRefreshPending
                    explicitRefreshPending = false
                    if (succeeded && (pending || ((visible || mainVisible) && progressVersion > loadedProgressVersion))) fetchHomeData()
                }
            }
        }
    }

    fun markRoundProgressDirty() {
        progressVersion++
        if (visible || mainVisible) fetchHomeData()
    }

    /** A delayed review event must never dirty the replacement account's Home state. */
    fun invalidateFlashcards(ownerGeneration: String) {
        if (activeSession?.generation != ownerGeneration) return
        markRoundProgressDirty()
        refresh()
    }

    /** Refresh authoritative aggregates only for the owner of the confirmed quiz. */
    fun invalidateQuiz(ownerGeneration: String): Boolean {
        if (activeSession?.generation != ownerGeneration) return false
        markRoundProgressDirty()
        refresh()
        return true
    }

    fun onResume() {
        if (visible) return
        visible = true
        if (progressVersion > loadedProgressVersion) fetchHomeData()
    }

    fun onPause() { visible = false }

    /** Called once for the shared shell, not by each tab or by recomposition. */
    fun onMainResume() {
        if (mainVisible) return
        mainVisible = true
        if (mainResumed || progressVersion > loadedProgressVersion) fetchHomeData()
        mainResumed = true
    }

    fun onMainPause() { mainVisible = false }

    /** Also runs when returning from a future review/library destination. In-flight reads are shared. */
    fun onPracticeOpened() { fetchHomeData() }

    /**
     * Chuyển tab trên thanh Bottom Navigation Bar
     */
    fun onTabSelected(tab: HomeTab) {
        _uiState.update { it.copy(selectedTab = tab) }
    }

    /**
     * Làm mới dữ liệu
     */
    fun refresh() {
        if (loading && progressVersion > loadingProgressVersion) explicitRefreshPending = true
        fetchHomeData()
    }
}
