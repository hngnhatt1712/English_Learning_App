package com.nhom21.english_learning_app.features.vocabulary

import com.nhom21.english_learning_app.core.feedback.FeedbackEffect
import com.nhom21.english_learning_app.core.feedback.FeedbackEvent

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.domain.model.QuizResult
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import java.math.BigDecimal

@Composable
internal fun VocabularyQuizResultScreen(result: QuizResult, onContinue: () -> Unit, onTryAgain: () -> Unit) {
    FeedbackEffect(if (result.passed) FeedbackEvent.Pass else FeedbackEvent.Fail, result.quizAttemptId)
    BackHandler(onBack = onContinue)
    val colors = roundColors()
    RoundFrame(header = { QuizPageHeader(onContinue) }, footer = {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            QuizAction(stringResource(R.string.quiz_continue), onContinue)
            QuizAction(stringResource(R.string.quiz_try_again), onTryAgain, secondary = true)
        }
    }) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
            OwlaMascot(if (result.passed) OwlaExpression.Happy else OwlaExpression.Encourage, Modifier.size(180.dp))
            Text(stringResource(R.string.quiz_completed), style = OwlaType.h1, color = colors.accentInk, textAlign = TextAlign.Center)
            // Formatting only: preserve the exact numeric score supplied by the server.
            Text(stringResource(R.string.quiz_score, BigDecimal.valueOf(result.scorePercent).stripTrailingZeros().toPlainString()),
                style = OwlaType.display, color = colors.accentInk)
            Text(stringResource(R.string.quiz_correct_count, result.correctCount, result.totalQuestions), style = OwlaType.h2, color = colors.ink)
            Text(stringResource(if (result.passed) R.string.quiz_passed else R.string.quiz_encourage), style = OwlaType.body,
                color = colors.ink, textAlign = TextAlign.Center)
            if (result.streak.learnedToday) Text(stringResource(R.string.quiz_streak, result.streak.current), style = OwlaType.body, color = colors.accentInk)
        }
    }
}
