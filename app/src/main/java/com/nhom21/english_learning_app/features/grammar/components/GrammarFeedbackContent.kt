package com.nhom21.english_learning_app.features.grammar.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.FeedbackSheet
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

/** The host controls input locking, disclosure and what happens after feedback. */
@Composable
internal fun GrammarFeedbackContent(
    question: Question,
    result: QuestionResult?,
    onContinue: () -> Unit,
    modifier: Modifier = Modifier,
    checking: Boolean = false,
    showCorrectAnswer: Boolean = false,
    showExplanation: Boolean = false,
    onRetry: (() -> Unit)? = null,
) {
    if (checking) {
        val colors = roundColors()
        Row(
            modifier.fillMaxWidth().padding(12.dp).semantics { liveRegion = LiveRegionMode.Polite },
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            CircularProgressIndicator(Modifier.size(24.dp), color = colors.accentInk, strokeWidth = 2.dp)
            Text(stringResource(R.string.grammar_question_checking), color = colors.ink, style = OwlaType.body)
        }
    } else if (result != null && result.questionId == question.id) {
        val retry = onRetry.takeUnless { result.isCorrect }
        key(result) {
            FeedbackSheet(
                visible = true,
                isCorrect = result.isCorrect,
                onContinue = retry ?: onContinue,
                modifier = modifier,
                correctAnswer = if (showCorrectAnswer) question.grammarFeedbackAnswer(result) else null,
                explanation = result.explanation.takeIf { showExplanation },
                headingLabel = stringResource(
                    if (result.isCorrect) R.string.grammar_question_correct else R.string.grammar_question_incorrect,
                ),
                explanationLabel = stringResource(R.string.grammar_question_why),
                continueLabel = stringResource(
                    if (retry != null) R.string.grammar_retry else R.string.grammar_detail_continue,
                ),
            )
        }
    }
}
