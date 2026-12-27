package com.nhom21.english_learning_app.features.review

import android.content.res.Configuration
import androidx.compose.runtime.Composable
import androidx.compose.ui.tooling.preview.Preview
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme

@Composable
private fun ResultPreview(state: ResultUiState, extra: ResultExtraAction? = null) {
    English_Learning_AppTheme(dynamicColor = false) {
        ResultScreenContent(state, onContinue = {}, onRetry = {}, extra = extra)
    }
}

private fun round(score: Double, stars: Int, passed: Boolean = true, streak: Int? = 1) = ResultUiState(
    "preview", ResultKind.Round, passed, score, streak, ResultTally.Stars(stars), passThresholdPercent = 70,
)

private fun quiz(correct: Int) = ResultUiState(
    "preview", ResultKind.Quiz, correct >= 7, correct * 10.0, 12, ResultTally.CorrectAnswers(correct, 10),
)

@Preview(name = "Round · 3 sao · sáng", widthDp = 360, heightDp = 780)
@Preview(name = "Round · 3 sao · tối", widthDp = 360, heightDp = 780, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun ThreeStarsPreview() = ResultPreview(round(100.0, 3))

@Preview(name = "Round · 1 sao", widthDp = 360, heightDp = 780)
@Preview(name = "Round · 1 sao · nhỏ · chữ lớn", widthDp = 320, heightDp = 480, fontScale = 1.5f)
@Composable
private fun OneStarPreview() = ResultPreview(round(79.6, 1))

@Preview(name = "Round · chưa đạt", widthDp = 360, heightDp = 780)
@Preview(name = "Round · chưa đạt · tối", widthDp = 360, heightDp = 780, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun FailedPreview() = ResultPreview(round(66.7, 0, passed = false))

@Preview(name = "Round · chưa có streak", widthDp = 360, heightDp = 780)
@Composable
private fun UnknownStreakPreview() = ResultPreview(round(87.5, 2, streak = null))

@Preview(name = "Quiz · 8/10", widthDp = 360, heightDp = 780)
@Preview(name = "Quiz · 8/10 · tối", widthDp = 360, heightDp = 780, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun QuizPreview() = ResultPreview(quiz(8), ResultExtraAction("Xem lại đáp án") {})

@Preview(name = "Quiz · 4/10", widthDp = 360, heightDp = 780)
@Composable
private fun LowQuizPreview() = ResultPreview(quiz(4))
