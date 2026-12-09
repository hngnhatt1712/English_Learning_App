package com.nhom21.english_learning_app.features.round

import android.content.res.Configuration
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.tooling.preview.Preview
import com.nhom21.english_learning_app.domain.model.MatchingItem
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.RoundUnlocks
import com.nhom21.english_learning_app.domain.model.Streak
import com.nhom21.english_learning_app.features.review.LevelUnlockScreen
import com.nhom21.english_learning_app.features.review.RepairedItems
import com.nhom21.english_learning_app.features.review.TopicCompleteScreen
import com.nhom21.english_learning_app.features.round.components.round5Colors
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import com.nhom21.english_learning_app.ui.theme.LocalRoundColors

private val previewActions = Round5Actions(
    onExit = {}, onRetry = {}, onStartRepair = {}, onFinishRepair = {},
    onSelectOption = { _, _ -> }, onCheckOption = {}, onNextOption = {}, onRetryOption = {},
    onSelectLeft = { _, _ -> }, onSelectRight = { _, _ -> }, onClearPairFeedback = { _, _ -> },
    onNextMatchingQuestion = {}, claimMatchingNotice = { _, _ -> false },
    onToken = { _, _ -> }, onText = { _, _ -> }, onMode = {},
    onCheckApplication = {}, onRetryAnswer = {}, onNextApplication = {},
)

private val meaning = Round2UiState.Question(
    Round2Question(
        id = "meaning",
        variant = Round2Variant.Text,
        prompt = "Từ «sister» nghĩa là gì?",
        options = listOf(
            Round2Option("father", "bố"),
            Round2Option("mother", "mẹ"),
            Round2Option("sister", "chị gái / em gái"),
            Round2Option("brother", "anh trai / em trai"),
        ),
    ),
    number = 1, total = 6, selectedOptionId = "sister", savedStars = 2,
)

@Composable
private fun ReviewPreview(state: Round5UiState, intro: Boolean = false, topicName: String = "Gia đình") {
    English_Learning_AppTheme(dynamicColor = false) {
        val artwork = rememberRound3DemoArtwork()
        Round5Screen(
            roundId = "preview", state = state, actions = previewActions,
            topicName = topicName, previousStreak = 4, showIntro = intro,
            imageContent = { key, modifier -> Round3DemoImage(artwork, key, modifier) },
        )
    }
}

@Preview(name = "Mở đầu ôn tổng hợp", widthDp = 360, heightDp = 720)
@Composable
private fun Round5IntroPreview() = ReviewPreview(Round5UiState.Question.Choice(meaning), intro = true)

@Preview(name = "Chọn nghĩa · Đã chọn", widthDp = 360, heightDp = 720)
@Preview(name = "Chọn nghĩa · 130%", widthDp = 320, heightDp = 600, fontScale = 1.3f)
@Composable
private fun Round5MeaningPreview() = ReviewPreview(Round5UiState.Question.Choice(meaning))

@Preview(name = "Chọn hình · 2×2", widthDp = 360, heightDp = 720)
@Composable
private fun Round5PicturePreview() = ReviewPreview(
    Round5UiState.Question.Choice(
        Round2UiState.Question(
            Round2Question(
                id = "picture", variant = Round2Variant.Picture, prompt = "strawberry",
                options = listOf("strawberry", "grape", "pear", "cherry").map { Round2Option(it, imageUrl = it) },
            ),
            number = 2, total = 6, selectedOptionId = "strawberry", savedStars = 2,
        ),
    ),
    topicName = "Trái cây",
)

@Preview(name = "Ghép cặp · Đang chọn", widthDp = 360, heightDp = 720)
@Composable
private fun Round5MatchingPreview() = ReviewPreview(
    Round5UiState.Question.Matching(
        Round3UiState.Question(
            question = MatchingQuestion(
                id = "matching", prompt = "Ghép từ với nghĩa",
                left = listOf(MatchingItem("sister", "sister", null), MatchingItem("brother", "brother", null)),
                right = listOf(MatchingItem("brother-meaning", "anh trai", null), MatchingItem("sister-meaning", "chị gái", null)),
            ),
            number = 3, questionCount = 6, totalQuestions = 7, savedStars = 2, selectedLeftId = "sister",
        ),
    ),
)

@Preview(name = "Điền từ · Bàn phím", widthDp = 360, heightDp = 720)
@Preview(name = "Điền từ · Tối, 130%", widthDp = 320, heightDp = 540, fontScale = 1.3f, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun Round5FillPreview() = ReviewPreview(
    Round5UiState.Question.Application(
        Round4UiState.Question(
            question = Question(
                "fill", 5, "Quả nho có màu tím.", "grape", null,
                QuestionContent.FillBlank("The ___ are purple.", null),
            ),
            number = 5, total = 6, draft = "grapes",
        ),
    ),
    topicName = "Trái cây",
)

@Preview(name = "Dịch câu · Thẻ từ", widthDp = 360, heightDp = 720)
@Composable
private fun Round5TranslatePreview() = ReviewPreview(
    Round5UiState.Question.Application(Round4UiState.Question(round4Translate, 4, 6)),
)

@Preview(name = "Sắp xếp câu", widthDp = 360, heightDp = 720)
@Composable
private fun Round5OrderPreview() = ReviewPreview(
    Round5UiState.Question.Application(Round4UiState.Question(round4Order, 6, 6)),
)

@Preview(name = "Mời sửa lỗi", widthDp = 360, heightDp = 720)
@Composable
private fun Round5RepairPreview() = ReviewPreview(Round5UiState.RepairIntro(2))

@Preview(name = "Đang tải Round 5", widthDp = 360, heightDp = 720)
@Composable
private fun Round5LoadingPreview() = ReviewPreview(Round5UiState.Loading)

@Preview(name = "Round 5 chưa có câu hỏi", widthDp = 360, heightDp = 720)
@Composable
private fun Round5EmptyPreview() = ReviewPreview(Round5UiState.Empty)

@Preview(name = "Lỗi tải Round 5", widthDp = 360, heightDp = 720)
@Composable
private fun Round5ErrorPreview() = ReviewPreview(Round5UiState.Error())

@Preview(name = "Round 5 đang khóa", widthDp = 360, heightDp = 720)
@Composable
private fun Round5LockedPreview() = ReviewPreview(Round5UiState.Locked)

@Preview(name = "Round 5 đang nộp bài", widthDp = 360, heightDp = 720)
@Composable
private fun Round5SubmittingPreview() = ReviewPreview(Round5UiState.Submitting())

@Preview(name = "Đang kiểm tra đáp án", widthDp = 360, heightDp = 720)
@Composable
private fun Round5CheckingPreview() = ReviewPreview(
    Round5UiState.Question.Choice(meaning.copy(checking = true)),
)

@Preview(name = "Sửa câu đã sai", widthDp = 360, heightDp = 720)
@Composable
private fun Round5RepairQuestionPreview() = ReviewPreview(
    Round5UiState.Question.Choice(
        meaning.copy(
            number = 1,
            total = 2,
            selectedOptionId = null,
            repair = RepairProgress(repairedCount = 0, total = 2, stars = 2),
        ),
    ),
)

private fun result(score: Double, stars: Int, bestStars: Int, passed: Boolean, correctCount: Int) = RoundResult(
    roundId = "preview", totalQuestions = 6, correctCount = correctCount, scorePercent = score,
    passThresholdPercent = 70, passed = passed, stars = stars, bestStars = bestStars,
    isNewBest = passed, bestScorePercent = if (bestStars == 3) 100.0 else score,
    attempts = 2, results = emptyList(),
    unlocks = RoundUnlocks(null, topicCompleted = passed, nextTopicId = "house".takeIf { passed },
        levelCompleted = false, nextLevelId = null),
    streak = Streak(5, "2026-11-17", true),
)

@Preview(name = "Đã qua · 83%, 2 sao", widthDp = 360, heightDp = 720)
@Preview(name = "Đã qua · Tối", widthDp = 360, heightDp = 720, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun Round5PassedPreview() = ReviewPreview(
    Round5UiState.Completed(result(83.0, 2, 2, true, 5), resultId = 1, repairedCount = 1, repairTotal = 1),
)

@Preview(name = "Chưa qua · 50%, 0 sao · Tốt nhất 3 sao", widthDp = 360, heightDp = 720)
@Composable
private fun Round5FailedPreview() = ReviewPreview(
    Round5UiState.Completed(result(50.0, 0, 3, false, 3), resultId = 2, repairTotal = 3),
)

@Preview(name = "Đã qua · 75%, 1 sao", widthDp = 360, heightDp = 720)
@Composable
private fun Round5OneStarPreview() = ReviewPreview(
    Round5UiState.Completed(result(75.0, 1, 1, true, 5), resultId = 3),
)

@Preview(name = "Đã qua · 100%, 3 sao", widthDp = 360, heightDp = 720)
@Composable
private fun Round5ThreeStarsPreview() = ReviewPreview(
    Round5UiState.Completed(result(100.0, 3, 3, true, 6), resultId = 4),
)

@Preview(name = "Hoàn thành chủ đề", widthDp = 360, heightDp = 720)
@Preview(name = "Topic · nhỏ · chữ lớn", widthDp = 320, heightDp = 480, fontScale = 1.3f)
@Composable
private fun Round5TopicPreview() {
    English_Learning_AppTheme(dynamicColor = false) {
        CompositionLocalProvider(LocalRoundColors provides round5Colors()) {
            TopicCompleteScreen("Gia đình", 13, RepairedItems(2, 2), {}, {})
        }
    }
}

@Preview(name = "Mở khóa Level", widthDp = 360, heightDp = 720)
@Preview(name = "Level · nhỏ · chữ lớn · tối", widthDp = 320, heightDp = 480, fontScale = 1.3f, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun Round5LevelPreview() {
    English_Learning_AppTheme(dynamicColor = false) {
        CompositionLocalProvider(LocalRoundColors provides round5Colors()) {
            LevelUnlockScreen("A2", {}, {})
        }
    }
}
