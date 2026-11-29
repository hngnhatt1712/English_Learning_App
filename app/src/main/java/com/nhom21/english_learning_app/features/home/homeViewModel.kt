package com.nhom21.english_learning_app.features.home

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.data.repository.HomeRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * ViewModel quản lý dữ liệu và hành động trên màn hình Home (HomeScreen).
 */
@HiltViewModel
class HomeViewModel @Inject constructor(
    private val homeRepository: HomeRepository,
) : ViewModel() {

    private val _uiState = MutableStateFlow(HomeUiState(
        currentStreak = 0, learnedToday = false, levelName = "", currentTopicName = "",
        topicOrder = 0, totalRounds = 0, flashcardCount = 0, reviewCount = 0, hasPracticeNotification = false,
    ))
    val uiState: StateFlow<HomeUiState> = _uiState.asStateFlow()
    private var loading = false
    private var visible = false
    private var progressVersion = 0L
    private var loadedProgressVersion = 0L

    init {
        fetchHomeData()
    }

    /**
     * Tải dữ liệu dashboard tổng quan từ backend GET /api/v1/home
     */
    fun fetchHomeData() {
        if (loading) return
        loading = true
        val requestVersion = progressVersion
        _uiState.update { it.copy(isLoading = true, errorMessage = null, refreshError = null) }

        viewModelScope.launch {
            var succeeded = false
            try {
                when (val result = homeRepository.getHomeData()) {
                    is ApiResult.Success -> {
                        val data = result.data
                        val currentTopic = data.currentTopic
                        val level = data.level
                        val streak = data.streak

                        val totalRoundsCount = currentTopic?.roundsTotal ?: 0
                        val currentRoundNum = currentTopic?.round?.roundNumber ?: 0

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
                                progressPercent = (currentTopic?.progressPercent ?: 0f) / 100f,
                                flashcardCount = data.flashcardCount,
                                reviewCount = data.reviewCount,
                                hasPracticeNotification = (data.reviewCount) > 0,
                                errorMessage = null,
                                refreshError = null,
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
                loading = false
                _uiState.update { it.copy(isLoading = false) }
                // A submission can finish while an older Home request is in flight.
                if (succeeded && visible && progressVersion > loadedProgressVersion) fetchHomeData()
            }
        }
    }

    fun markRoundProgressDirty() {
        progressVersion++
        if (visible) fetchHomeData()
    }

    fun onResume() {
        if (visible) return
        visible = true
        if (progressVersion > loadedProgressVersion) fetchHomeData()
    }

    fun onPause() { visible = false }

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
        fetchHomeData()
    }
}
