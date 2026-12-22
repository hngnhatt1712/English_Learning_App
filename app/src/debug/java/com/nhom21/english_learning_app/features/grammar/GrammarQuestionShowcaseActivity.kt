package com.nhom21.english_learning_app.features.grammar

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.tooling.preview.PreviewParameter
import androidx.compose.ui.tooling.preview.PreviewParameterProvider
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.features.grammar.components.GrammarAnswerDraft
import com.nhom21.english_learning_app.features.grammar.components.GrammarFeedbackContent
import com.nhom21.english_learning_app.features.grammar.components.GrammarQuestionContent
import com.nhom21.english_learning_app.features.grammar.components.grammarOptionAnswer
import com.nhom21.english_learning_app.features.grammar.components.grammarOptionId
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

/** Fixture-only activity. It has no network or production navigation entry point. */
class GrammarQuestionShowcaseActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            English_Learning_AppTheme { GrammarQuestionShowcaseScreen() }
        }
    }
}

@Composable
private fun GrammarQuestionShowcaseScreen(
    initial: GrammarFixture = GrammarFixture.MULTIPLE_CHOICE,
    initialMode: GrammarFixtureMode = GrammarFixtureMode.EDITABLE,
    initialAnswer: String? = null,
) {
    var fixture by rememberSaveable { mutableStateOf(initial) }
    var mode by rememberSaveable { mutableStateOf(initialMode) }
    var revision by rememberSaveable { mutableIntStateOf(0) }
    val focus = LocalFocusManager.current

    val question = fixture.question(revision)
    var value by rememberSaveable(question.id) { mutableStateOf(if (fixture == initial && revision == 0) initialAnswer else null) }
    val answer = value?.let {
        if (fixture == GrammarFixture.FILL_BLANK || fixture == GrammarFixture.WORD_BANK) Answer.FillBlank(it)
        else question.content.grammarOptionAnswer(it)
    }
    val draft = GrammarAnswerDraft(question.id, answer)
    val checking = mode == GrammarFixtureMode.CHECKING
    val result = when (mode) {
        GrammarFixtureMode.CORRECT -> fixture.feedback(question, isCorrect = true, includeExplanation = false)
        GrammarFixtureMode.INCORRECT, GrammarFixtureMode.RETRY -> fixture.feedback(question, isCorrect = false, includeExplanation = true)
        GrammarFixtureMode.INCORRECT_NO_EXPLANATION -> fixture.feedback(question, isCorrect = false, includeExplanation = false)
        else -> null
    }
    val colors = roundColors()
    val returnToEdit = { mode = GrammarFixtureMode.EDITABLE }

    RoundFrame(
        header = {
            Column(Modifier.fillMaxWidth()) {
                Text(fixture.label, color = colors.ink, style = OwlaType.h1)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    ShowcaseMenu("Dạng câu", GrammarFixture.entries, { it.label }) {
                        focus.clearFocus()
                        fixture = it
                        returnToEdit()
                    }
                    ShowcaseMenu("Trạng thái", GrammarFixtureMode.entries, { it.label }) {
                        focus.clearFocus()
                        mode = it
                    }
                    TextButton(
                        onClick = {
                            focus.clearFocus()
                            revision++
                            returnToEdit()
                        },
                        modifier = Modifier.heightIn(min = 48.dp),
                    ) { Text("Câu mới") }
                }
            }
        },
        footer = {
            Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                val payload = when (answer) {
                    null -> "Unanswered"
                    is Answer.FillBlank -> "text=[${answer.text}]"
                    else -> "optionId=" + answer.grammarOptionId()
                }
                Text("Draft: " + payload, color = colors.ink, style = OwlaType.caption)
                if (checking || result != null) {
                    GrammarFeedbackContent(
                        question = question,
                        result = result,
                        onContinue = returnToEdit,
                        checking = checking,
                        showCorrectAnswer = mode != GrammarFixtureMode.RETRY,
                        showExplanation = true,
                        onRetry = returnToEdit.takeIf { mode == GrammarFixtureMode.RETRY },
                    )
                } else {
                    Owla3DButton(
                        text = "Kiểm tra mẫu",
                        onClick = { focus.clearFocus(); mode = GrammarFixtureMode.CHECKING },
                        enabled = mode == GrammarFixtureMode.EDITABLE && draft.answerForCheck(question) != null,
                        baseColor = colors.primaryFace,
                        shadowColor = colors.primaryBase,
                        textColor = colors.primaryLabel,
                        height = 56.dp,
                    )
                }
            }
        },
    ) {
        key(question.id) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 8.dp)) {
                GrammarQuestionContent(
                    question,
                    draft,
                    onAnswerChanged = { change ->
                        value = when (val changed = change.answerFor(question)) {
                            is Answer.FillBlank -> changed.text
                            else -> changed?.grammarOptionId()
                        }
                    },
                    enabled = mode == GrammarFixtureMode.EDITABLE,
                )
            }
        }
    }
}

@Composable
private fun <T> ShowcaseMenu(label: String, items: List<T>, title: (T) -> String, onSelect: (T) -> Unit) {
    var open by rememberSaveable { mutableStateOf(false) }
    Box {
        TextButton(onClick = { open = true }, modifier = Modifier.heightIn(min = 48.dp)) { Text(label) }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            items.forEach { item ->
                DropdownMenuItem(text = { Text(title(item)) }, onClick = { open = false; onSelect(item) })
            }
        }
    }
}

internal data class GrammarPreviewCase(
    val fixture: GrammarFixture,
    val mode: GrammarFixtureMode = GrammarFixtureMode.EDITABLE,
    val answer: String? = null,
)

internal class GrammarPreviewCases : PreviewParameterProvider<GrammarPreviewCase> {
    override val values = sequenceOf(
        GrammarPreviewCase(GrammarFixture.MULTIPLE_CHOICE),
        GrammarPreviewCase(GrammarFixture.MULTIPLE_CHOICE, answer = "mc-goes"),
        GrammarPreviewCase(GrammarFixture.CORRECTION),
        GrammarPreviewCase(GrammarFixture.COMPLETION),
        GrammarPreviewCase(GrammarFixture.FILL_BLANK),
        GrammarPreviewCase(GrammarFixture.FILL_BLANK, GrammarFixtureMode.CORRECT),
        GrammarPreviewCase(GrammarFixture.CORRECTION, GrammarFixtureMode.INCORRECT),
    )
}

@Preview(widthDp = 360, heightDp = 720)
@Composable
private fun GrammarQuestionPreview(@PreviewParameter(GrammarPreviewCases::class) case: GrammarPreviewCase) {
    English_Learning_AppTheme { GrammarQuestionShowcaseScreen(case.fixture, case.mode, case.answer) }
}
