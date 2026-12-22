package com.nhom21.english_learning_app.features.grammar.practice

import androidx.activity.compose.BackHandler
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.EmptyState
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.foundation.layout.fillMaxWidth
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.features.grammar.components.GrammarGameQuestion
import com.nhom21.english_learning_app.features.grammar.components.GrammarStatus
import com.nhom21.english_learning_app.features.grammar.components.grammarGameError
import com.nhom21.english_learning_app.features.round.components.RoundExitDialog
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.features.round.components.RoundHeading
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun GrammarPracticeRoute(
    lessonTitle: String?,
    onExit: () -> Unit,
    onFinish: () -> Unit,
    viewModel: GrammarPracticeViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    var exitPrompt by rememberSaveable { mutableStateOf(false) }
    val exit = {
        if (viewModel.close()) onExit()
    }
    val requestExit = {
        if (state is GrammarPracticeUiState.Playing) exitPrompt = true else exit()
    }
    BackHandler(onBack = requestExit)
    val title = stringResource(R.string.grammar_detail_practice)
    val closeLabel = stringResource(R.string.grammar_game_close)

    when (val current = state) {
        is GrammarPracticeUiState.Playing -> {
            val question = current.question
            GrammarGameQuestion(
                title = title,
                subtitle = lessonTitle,
                question = question,
                index = current.index,
                total = current.questions.size,
                draft = current.draft,
                checking = current.phase is PracticeQuestionPhase.Checking,
                feedback = (current.phase as? PracticeQuestionPhase.Feedback)?.result,
                error = (current.phase as? PracticeQuestionPhase.Ready)?.error,
                onExit = requestExit,
                onAnswerChanged = viewModel::changeAnswer,
                onCheck = { viewModel.check(question.id) },
                onContinue = { viewModel.advance(question.id) },
            )
        }
        is GrammarPracticeUiState.Completed -> RoundFrame(
            header = { RoundHeading(title, lessonTitle, requestExit, closeDescription = closeLabel) },
            footer = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    RoundPrimaryButton(stringResource(R.string.grammar_practice_finish), onClick = {
                        if (viewModel.close()) onFinish()
                    })
                    RoundNeutralButton(stringResource(R.string.grammar_practice_restart), viewModel::reload)
                }
            },
        ) {
            val colors = roundColors()
            Column(
                Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                OwlaMascot(OwlaExpression.Happy, Modifier.size(160.dp))
                Text(
                    stringResource(R.string.grammar_practice_completed),
                    Modifier.semantics { heading() },
                    color = colors.accentInk, style = OwlaType.h1, textAlign = TextAlign.Center,
                )
                Text(
                    stringResource(R.string.grammar_practice_completed_count, current.total, current.total),
                    color = colors.ink, style = OwlaType.body, textAlign = TextAlign.Center,
                )
            }
        }
        else -> RoundFrame(
            header = { RoundHeading(title, lessonTitle, requestExit, closeDescription = closeLabel) },
        ) {
            when (current) {
                GrammarPracticeUiState.Loading -> LoadingSkeleton(Modifier.fillMaxWidth().padding(16.dp), shimmer = true) {
                    SkeletonBlock(48.dp, Modifier.fillMaxWidth())
                    repeat(3) { SkeletonBlock(64.dp, Modifier.fillMaxWidth()) }
                }
                GrammarPracticeUiState.Empty -> EmptyState(
                    title = stringResource(R.string.grammar_detail_practice_empty),
                    actionLabel = stringResource(R.string.grammar_practice_back_to_lesson),
                    onAction = exit,
                )
                is GrammarPracticeUiState.LoadError -> ErrorState(ErrorMapper.map(current.type), onRetry = viewModel::reload)
                else -> Unit
            }
        }
    }
    if (exitPrompt) {
        RoundExitDialog(
            onKeepLearning = { exitPrompt = false },
            onLeave = {
                exitPrompt = false
                exit()
            },
            title = stringResource(R.string.grammar_practice_exit_title),
            body = stringResource(R.string.grammar_practice_exit_body),
            keepLearningLabel = stringResource(R.string.grammar_game_stay),
            leaveLabel = stringResource(R.string.grammar_game_leave),
        )
    }
}
