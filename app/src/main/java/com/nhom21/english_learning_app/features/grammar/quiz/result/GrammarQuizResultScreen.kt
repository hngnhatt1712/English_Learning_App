package com.nhom21.english_learning_app.features.grammar.quiz.result

import com.nhom21.english_learning_app.core.feedback.FeedbackEffect
import com.nhom21.english_learning_app.core.feedback.FeedbackEvent

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.core.os.ConfigurationCompat
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.features.grammar.quiz.GrammarQuizUiState
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.features.round.components.RoundHeading
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import java.math.BigDecimal
import java.text.NumberFormat

@Composable
internal fun GrammarQuizResultScreen(
    submitted: GrammarQuizUiState.Submitted,
    lessonTitle: String?,
    onFinish: () -> Unit,
    onRetake: () -> Unit,
) {
    val result = submitted.result
    FeedbackEffect(if (result.passed) FeedbackEvent.Pass else FeedbackEvent.Fail, result.quizAttemptId)
    val colors = roundColors()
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

    val locale = ConfigurationCompat.getLocales(LocalConfiguration.current)[0] ?: java.util.Locale.getDefault()
    val score = remember(locale, result.scorePercent) {
        val exact = BigDecimal.valueOf(result.scorePercent).stripTrailingZeros()
        NumberFormat.getNumberInstance(locale).apply {
            maximumFractionDigits = exact.scale().coerceAtLeast(0)
        }.format(exact)
    }
    RoundFrame(
        header = {
            RoundHeading(
                stringResource(R.string.grammar_quiz_game_title), lessonTitle, onFinish,
                closeDescription = stringResource(R.string.grammar_game_close),
            )
        },
        footer = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                RoundPrimaryButton(stringResource(R.string.grammar_practice_finish), onFinish)
                RoundNeutralButton(stringResource(R.string.grammar_quiz_retake), onRetake)
            }
        },
    ) {
        LazyColumn(
            Modifier.fillMaxSize(),
            contentPadding = PaddingValues(vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            item {
                OwlaMascot(
                    if (result.passed) OwlaExpression.Happy else OwlaExpression.Encourage,
                    Modifier.size(112.dp),
                )
            }
            item {
                Text(
                    stringResource(R.string.grammar_quiz_completed),
                    Modifier.semantics { heading() },
                    color = colors.accentInk, style = OwlaType.h1, textAlign = TextAlign.Center,
                )
            }
            item {
                Surface(
                    Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(24.dp),
                    color = colors.surface, border = BorderStroke(2.dp, colors.border),
                ) {
                    Column(
                        Modifier.padding(12.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            CircularProgressIndicator(
                                progress = { (result.scorePercent / 100.0).toFloat().coerceIn(0f, 1f) },
                                modifier = Modifier.size(128.dp).clearAndSetSemantics { },
                                color = colors.accentInk,
                                trackColor = colors.border,
                                strokeWidth = 9.dp,
                            )
                            Text(
                                stringResource(R.string.grammar_quiz_official_score, score),
                                color = colors.accentInk, style = OwlaType.h1,
                            )
                        }
                        Text(
                            stringResource(R.string.grammar_quiz_correct_count, result.correctCount, result.totalQuestions),
                            color = colors.ink, style = OwlaType.body,
                        )
                        if (review.size == result.totalQuestions) {
                            val incorrect = review.count { it.status == GrammarReviewStatus.Incorrect }
                            val unanswered = review.count { it.status == GrammarReviewStatus.Unanswered }
                            Text(stringResource(R.string.grammar_review_counts, incorrect, unanswered),
                                color = colors.ink, style = OwlaType.body, textAlign = TextAlign.Center)
                        }
                    }
                }
            }
            if (review.isNotEmpty()) {
                item {
                    RoundNeutralButton(stringResource(R.string.grammar_quiz_review), { reviewOpen = true })
                }
            }
        }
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
