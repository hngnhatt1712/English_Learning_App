package com.nhom21.english_learning_app.features.grammar.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.answerFeedbackMotion
import com.nhom21.english_learning_app.core.ui.components.AnswerOption
import com.nhom21.english_learning_app.core.ui.components.AnswerOptionState
import com.nhom21.english_learning_app.core.ui.components.WordChip
import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

/** Place in the caller's scrollable content. The screen owns IME insets and its footer. */
@Composable
internal fun GrammarQuestionContent(
    question: Question,
    draft: GrammarAnswerDraft,
    onAnswerChanged: (GrammarAnswerDraft) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    grade: Boolean? = null,
) {
    val colors = roundColors()
    val content = question.content
    val options = content.grammarOptions()
    val answer = draft.answerFor(question)
    val sentence = when (content) {
        is QuestionContent.SentenceCompletion -> content.sentence
        is QuestionContent.FillBlank -> content.sentence
        else -> null
    }
    val onAnswer: (Answer) -> Unit = { if (enabled) onAnswerChanged(GrammarAnswerDraft(question.id, it)) }
    key(question.id) {
        Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(question.prompt, Modifier.semantics { heading() }, color = colors.ink, style = OwlaType.h2)
            if (!sentence.isNullOrBlank() && sentence != question.prompt) {
                Surface(color = colors.surface, shape = RoundedCornerShape(16.dp)) {
                    Text(sentence, Modifier.fillMaxWidth().padding(16.dp), color = colors.ink, style = OwlaType.h2)
                }
            }
            when {
                options != null && options.isNotEmpty() -> {
                    Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        options.forEach { option ->
                            key(option.id) {
                                val selected = option.id == answer?.grammarOptionId()
                                AnswerOption(
                                    state = when {
                                        selected && grade == true -> AnswerOptionState.Correct
                                        selected && grade == false -> AnswerOptionState.Wrong
                                        selected -> AnswerOptionState.Selected
                                        enabled -> AnswerOptionState.Default
                                        else -> AnswerOptionState.Locked
                                    },
                                    selected = selected,
                                    enabled = enabled,
                                    onClick = { content.grammarOptionAnswer(option.id)?.let(onAnswer) },
                                ) {
                                    Text(option.text, Modifier.fillMaxWidth().padding(start = 16.dp, end = 44.dp, top = 12.dp, bottom = 12.dp),
                                        style = OwlaType.body, color = colors.ink)
                                }
                            }
                        }
                    }
                }
                content is QuestionContent.FillBlank -> GrammarFillBlank(
                    text = (answer as? Answer.FillBlank)?.text.orEmpty(),
                    wordBank = content.wordBank,
                    enabled = enabled,
                    onTextChanged = { onAnswer(Answer.FillBlank(it)) },
                    modifier = answerFeedbackMotion(question.id, grade),
                )
                else -> Text(stringResource(R.string.grammar_question_unavailable), color = colors.ink, style = OwlaType.body)
            }
        }
    }
}

@Composable
private fun GrammarFillBlank(
    text: String,
    wordBank: List<String>?,
    enabled: Boolean,
    onTextChanged: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (!wordBank.isNullOrEmpty()) {
        FlowRow(
            modifier.fillMaxWidth().selectableGroup(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            wordBank.forEach { word ->
                WordChip(text = word, selected = word == text, enabled = enabled, onClick = { onTextChanged(word) })
            }
        }
    } else {
        val colors = roundColors()
        val focus = LocalFocusManager.current
        OutlinedTextField(
            value = text,
            onValueChange = onTextChanged,
            modifier = modifier.fillMaxWidth().heightIn(min = 56.dp),
            enabled = enabled,
            label = { Text(stringResource(R.string.grammar_question_answer)) },
            textStyle = OwlaType.body,
            singleLine = true,
            shape = RoundedCornerShape(16.dp),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done, autoCorrectEnabled = false),
            keyboardActions = KeyboardActions(onDone = { focus.clearFocus() }),
            colors = OutlinedTextFieldDefaults.colors(
                focusedTextColor = colors.ink,
                unfocusedTextColor = colors.ink,
                disabledTextColor = colors.ink,
                focusedBorderColor = colors.accentInk,
                unfocusedBorderColor = colors.border,
                disabledBorderColor = colors.border,
                focusedLabelColor = colors.accentInk,
                unfocusedLabelColor = colors.ink,
                disabledLabelColor = colors.ink,
            ),
        )
    }
}
