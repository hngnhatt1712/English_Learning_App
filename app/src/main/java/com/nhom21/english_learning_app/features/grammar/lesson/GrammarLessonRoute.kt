package com.nhom21.english_learning_app.features.grammar.lesson

import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.domain.model.Level

@Composable
internal fun GrammarLessonRoute(
    onBack: () -> Unit,
    levels: List<Level> = emptyList(),
    onStartPractice: ((String) -> Unit)? = null,
    viewModel: GrammarLessonViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val ready = state.content as? GrammarLessonContent.Ready
    val step = ready?.step
    val levelName = ready?.lesson?.levelId?.let { id -> levels.firstOrNull { it.id == id }?.name }
    val goBack = {
        if (step == null || step == GrammarLessonStep.EXPLANATION) onBack()
        else viewModel.previousStep(step)
    }
    BackHandler(enabled = step != null && step != GrammarLessonStep.EXPLANATION, onBack = goBack)

    GrammarLessonScreen(
        state = state,
        onBack = goBack,
        onNextStep = viewModel::nextStep,
        onRetry = viewModel::retry,
        onStartPractice = onStartPractice,
        levelName = levelName,
    )
}
