package com.nhom21.english_learning_app.features.progress

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.features.home.HomeViewModel

@Composable
internal fun ProgressRoute(
    home: HomeViewModel?,
    onBack: () -> Unit,
    onReview: () -> Unit,
    onMemoryLab: () -> Unit,
    viewModel: ProgressViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val homeState = home?.uiState?.collectAsStateWithLifecycle()?.value
    val summary = homeState?.progressSummary?.takeIf { it.generation == state.ownerGeneration }
    var reviewOpened by rememberSaveable { mutableStateOf(false) }

    LifecycleResumeEffect(viewModel) {
        if (reviewOpened) {
            reviewOpened = false
            viewModel.refreshAfterReview()
            home?.refreshIfDirty()
        }
        onPauseOrDispose {}
    }
    ProgressScreen(
        state = state,
        selectedLevelId = summary?.levelId,
        streak = summary?.streak,
        onBack = onBack,
        onTab = viewModel::selectTab,
        onToggleLevel = { viewModel.toggleLevel(it, summary?.levelId) },
        onRefresh = {
            viewModel.refresh()
            if (summary?.streak == null) home?.refresh() else home?.refreshIfDirty()
        },
        onMemoryLab = onMemoryLab,
        onReview = {
            if (!reviewOpened) {
                reviewOpened = true
                onReview()
            }
        },
    )
}
