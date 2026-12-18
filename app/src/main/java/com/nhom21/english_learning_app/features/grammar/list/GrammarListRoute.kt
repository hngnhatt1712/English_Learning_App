package com.nhom21.english_learning_app.features.grammar.list

import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle

@Composable
internal fun GrammarListRoute(
    onBack: () -> Unit,
    onOpenLesson: ((String) -> Unit)? = null,
    onOpenQuiz: ((String) -> Unit)? = null,
    viewModel: GrammarListViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    LifecycleResumeEffect(viewModel) {
        viewModel.refreshIfNeeded()
        onPauseOrDispose { }
    }
    GrammarListScreen(
        state = state,
        onBack = onBack,
        onSelectLevel = viewModel::selectLevel,
        onRetry = viewModel::retry,
        onRetryLevels = viewModel::loadLevels,
        onLessonSelected = when (state.mode) {
            GrammarListMode.LESSON -> onOpenLesson
            GrammarListMode.QUIZ -> onOpenQuiz
        },
    )
}
