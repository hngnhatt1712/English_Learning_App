package com.nhom21.english_learning_app.features.vocabulary

import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import com.nhom21.english_learning_app.features.review.ResultScreenContent
import com.nhom21.english_learning_app.features.review.toResultUiState
import com.nhom21.english_learning_app.domain.model.QuizResult

@Composable
internal fun VocabularyQuizResultScreen(result: QuizResult, onContinue: () -> Unit, onTryAgain: () -> Unit) {
    BackHandler(onBack = onContinue)
    ResultScreenContent(result.toResultUiState(), onContinue = onContinue, onRetry = onTryAgain)
}
