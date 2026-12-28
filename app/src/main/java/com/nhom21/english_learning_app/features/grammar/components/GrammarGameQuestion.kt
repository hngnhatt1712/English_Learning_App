package com.nhom21.english_learning_app.features.grammar.components

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.features.round.components.RoundButtonLabel
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.features.round.components.RoundHeading
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun GrammarGameQuestion(
    title: String,
    subtitle: String?,
    question: Question,
    index: Int,
    total: Int,
    draft: GrammarAnswerDraft,
    checking: Boolean,
    feedback: QuestionResult?,
    error: ApiErrorType?,
    onExit: () -> Unit,
    onAnswerChanged: (GrammarAnswerDraft) -> Unit,
    onCheck: () -> Unit,
    onContinue: () -> Unit,
) {
    val colors = roundColors()
    val focus = LocalFocusManager.current
    val typing = WindowInsets.ime.getBottom(LocalDensity.current) > 0
    RoundFrame(
        header = {
            // With large text on a low screen the title and the keyboard leave no room for the answer field.
            if (!typing) {
                RoundHeading(title, subtitle, onExit, closeDescription = stringResource(R.string.grammar_game_close))
            }
            ProgressPill(
                completed = index,
                total = total,
                caption = stringResource(R.string.grammar_game_question, index + 1, total),
                modifier = Modifier.padding(top = 8.dp, bottom = 4.dp),
            )
        },
        footer = {
            if (feedback != null) {
                key(question.id) {
                    GrammarFeedbackContent(
                        question, feedback, onContinue,
                        showCorrectAnswer = true, showExplanation = true,
                    )
                }
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (checking) {
                        GrammarFeedbackContent(question, null, onContinue, checking = true)
                    }
                    if (error != null) {
                        Text(
                            stringResource(grammarGameError(error, R.string.grammar_game_answer_error)),
                            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                            color = colors.dangerInk, style = OwlaType.body,
                        )
                    }
                    Owla3DButton(
                        text = stringResource(R.string.grammar_game_check),
                        onClick = {
                            focus.clearFocus()
                            onCheck()
                        },
                        baseColor = colors.primaryFace,
                        shadowColor = colors.primaryBase,
                        textColor = colors.primaryLabel,
                        enabled = checking || draft.answerForCheck(question) != null,
                        isLoading = checking,
                        height = 56.dp,
                        pressDepth = 6.dp,
                        labelStyle = RoundButtonLabel,
                    )
                }
            }
        },
    ) {
        key(question.id) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 12.dp)) {
                GrammarQuestionContent(question, draft, onAnswerChanged, enabled = !checking && feedback == null, grade = feedback?.isCorrect)
            }
        }
    }
}

@Composable
internal fun GrammarStatus(message: String, content: @Composable () -> Unit) {
    Column(
        Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(vertical = 16.dp)
            .semantics { liveRegion = LiveRegionMode.Polite },
        verticalArrangement = Arrangement.spacedBy(12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(message, color = roundColors().ink, style = OwlaType.body, textAlign = TextAlign.Center)
        content()
    }
}

@StringRes
internal fun grammarGameError(type: ApiErrorType, @StringRes fallback: Int): Int = when (type) {
    ApiErrorType.NETWORK -> R.string.grammar_network_error
    ApiErrorType.UNAUTHORIZED -> R.string.grammar_session_expired
    ApiErrorType.FORBIDDEN -> R.string.grammar_detail_forbidden
    ApiErrorType.LEVEL_LOCKED -> R.string.grammar_level_locked
    ApiErrorType.NOT_FOUND -> R.string.grammar_detail_not_found
    ApiErrorType.VALIDATION_ERROR -> R.string.grammar_game_invalid_answer
    else -> fallback
}
