package com.nhom21.english_learning_app.features.grammar.quiz.result


import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.features.review.ResultScreenContent
import com.nhom21.english_learning_app.features.review.ResultExtraAction
import com.nhom21.english_learning_app.features.review.toResultUiState
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.features.grammar.quiz.GrammarQuizUiState
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.features.round.components.RoundHeading
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun GrammarQuizResultScreen(
    submitted: GrammarQuizUiState.Submitted,
    lessonTitle: String?,
    onFinish: () -> Unit,
    onRetake: () -> Unit,
) {
    val result = submitted.result
    // Keeps the saved state of the result page while another page covers it, so it does not celebrate again.
    val resultPage = rememberSaveableStateHolder()
    var reviewOpen by rememberSaveable(result.quizAttemptId) { mutableStateOf(false) }
    val review = remember(submitted) { grammarQuizReview(submitted.questions, submitted.answers, result) }
    if (reviewOpen) {
        val closeReview = { reviewOpen = false }
        BackHandler(onBack = closeReview)
        RoundFrame(
            header = {
                val title = stringResource(R.string.grammar_quiz_review)
                RoundHeading(title, lessonTitle, closeReview, closeDescription = stringResource(R.string.grammar_game_close))
            },
        ) {
            LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(review, key = { it.question.id }) { GrammarQuizAnswerCard(it) }
            }
        }
        return
    }

    val reviewLabel = stringResource(R.string.result_review_answers)
    val page = result.toResultUiState()
    resultPage.SaveableStateProvider(page.id) {
        ResultScreenContent(
            page, onContinue = onFinish, onRetry = onRetake,
            extra = if (review.isEmpty()) null else ResultExtraAction(reviewLabel) { reviewOpen = true },
        )
    }
}

@Composable
private fun GrammarQuizAnswerCard(item: GrammarReviewItem) {
    val colors = roundColors()
    var explanationOpen by rememberSaveable(item.question.id) { mutableStateOf(false) }
    val (statusLabel, statusColor) = when (item.status) {
        GrammarReviewStatus.Correct -> R.string.grammar_question_correct to colors.successInk
        GrammarReviewStatus.Incorrect -> R.string.grammar_question_incorrect to colors.dangerInk
        GrammarReviewStatus.Unanswered -> R.string.grammar_review_unanswered to colors.ink
    }
    Surface(
        Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp), color = colors.surface,
        border = BorderStroke(2.dp, colors.border),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    stringResource(R.string.grammar_review_number, item.number),
                    Modifier.weight(1f).semantics { heading() },
                    color = colors.ink, style = OwlaType.h2,
                )
                Text(stringResource(statusLabel), color = statusColor, style = OwlaType.body)
            }
            Text(item.question.prompt, color = colors.ink, style = OwlaType.body)
            val sentence = when (val content = item.question.content) {
                is QuestionContent.FillBlank -> content.sentence
                is QuestionContent.SentenceCompletion -> content.sentence
                else -> null
            }
            if (!sentence.isNullOrBlank() && sentence != item.question.prompt) {
                Text(sentence, color = colors.ink, style = OwlaType.h2)
            }
            if (item.status != GrammarReviewStatus.Unanswered) {
                val answer = when (val submitted = item.submittedAnswer) {
                    null -> stringResource(R.string.grammar_review_answer_unavailable)
                    "" -> stringResource(R.string.grammar_review_empty_text)
                    else -> submitted
                }
                Text(stringResource(R.string.grammar_review_your_answer, answer), color = colors.ink, style = OwlaType.body)
            }
            item.correctAnswer?.let {
                Text(stringResource(R.string.grammar_review_correct_answer, it), color = colors.successInk, style = OwlaType.body)
            }
            item.explanation?.let { explanation ->
                val disclosure = stringResource(
                    if (explanationOpen) R.string.grammar_review_expanded else R.string.grammar_review_collapsed,
                )
                TextButton(
                    onClick = { explanationOpen = !explanationOpen },
                    modifier = Modifier.heightIn(min = 48.dp).semantics { stateDescription = disclosure },
                ) {
                    Text(stringResource(R.string.grammar_question_why), color = colors.accentInk)
                }
                if (explanationOpen) Text(explanation, color = colors.ink, style = OwlaType.body)
            }
        }
    }
}
