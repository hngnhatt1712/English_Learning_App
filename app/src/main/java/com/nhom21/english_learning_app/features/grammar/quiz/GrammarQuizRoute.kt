package com.nhom21.english_learning_app.features.grammar.quiz

import android.util.Log
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.EmptyState
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.foundation.layout.fillMaxWidth
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.features.grammar.quiz.result.GrammarQuizResultScreen
import com.nhom21.english_learning_app.features.grammar.components.GrammarGameQuestion
import com.nhom21.english_learning_app.features.grammar.components.GrammarStatus
import com.nhom21.english_learning_app.features.grammar.components.grammarGameError
import com.nhom21.english_learning_app.features.round.components.RoundExitDialog
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.features.round.components.RoundHeading
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun GrammarQuizRoute(
    lessonTitle: String?,
    onExit: () -> Unit,
    onSubmitted: (String) -> Unit,
    viewModel: GrammarQuizViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    var showExit by rememberSaveable { mutableStateOf(false) }
    val notifySubmitted = {
        viewModel.consumeSubmissionNotification()?.let { generation ->
            if ((state as? GrammarQuizUiState.Submitted)?.feedbackDisagreed == true) {
                Log.w("GrammarQuiz", "Check feedback differed from the official result")
            }
            onSubmitted(generation)
        }
        Unit
    }
    val leave = {
        notifySubmitted()
        if (viewModel.close()) onExit()
    }
    val exit = {
        when (state) {
            is GrammarQuizUiState.Playing, is GrammarQuizUiState.ReadyToSubmit -> showExit = true
            GrammarQuizUiState.Submitting -> Unit
            else -> leave()
        }
    }
    BackHandler(onBack = exit)

    val title = stringResource(R.string.grammar_quiz_game_title)
    val close = stringResource(R.string.grammar_game_close)
    val heading: @Composable () -> Unit = { RoundHeading(title, lessonTitle, exit, closeDescription = close) }

    when (val content = state) {
        is GrammarQuizUiState.Playing -> {
            val question = content.question
            GrammarGameQuestion(
                title = title,
                subtitle = lessonTitle,
                question = question,
                index = content.index,
                total = content.questions.size,
                draft = content.draft,
                checking = content.phase is QuizQuestionPhase.Checking,
                feedback = (content.phase as? QuizQuestionPhase.Feedback)?.result,
                error = (content.phase as? QuizQuestionPhase.Ready)?.error,
                onExit = exit,
                onAnswerChanged = viewModel::changeAnswer,
                onCheck = { viewModel.check(question.id) },
                onContinue = { viewModel.advance(question.id) },
            )
        }
        is GrammarQuizUiState.ReadyToSubmit -> RoundFrame(
            header = heading,
            footer = { RoundPrimaryButton(stringResource(R.string.grammar_quiz_submit), viewModel::submit) },
        ) {
            GrammarStatus(stringResource(
                R.string.grammar_quiz_ready_count, content.prepared.submission.answers.size,
                content.prepared.questionIds.size,
            )) {}
        }
        GrammarQuizUiState.Submitting -> RoundFrame(header = {}) {
            GrammarStatus(stringResource(R.string.grammar_quiz_submitting)) {
                CircularProgressIndicator(Modifier.size(28.dp), color = roundColors().accentInk)
            }
        }
        is GrammarQuizUiState.Submitted -> {
            LaunchedEffect(content.result.quizAttemptId) { notifySubmitted() }
            GrammarQuizResultScreen(
                submitted = content,
                lessonTitle = lessonTitle,
                onFinish = leave,
                onRetake = {
                    notifySubmitted()
                    viewModel.retake()
                },
            )
        }
        else -> RoundFrame(header = heading) {
            when (content) {
                GrammarQuizUiState.Loading -> LoadingSkeleton(Modifier.fillMaxWidth().padding(16.dp), shimmer = true) {
                    SkeletonBlock(48.dp, Modifier.fillMaxWidth())
                    repeat(3) { SkeletonBlock(64.dp, Modifier.fillMaxWidth()) }
                }
                GrammarQuizUiState.Empty -> EmptyState(
                    title = stringResource(R.string.grammar_quiz_empty),
                    actionLabel = stringResource(R.string.grammar_quiz_back_to_list),
                    onAction = leave,
                )
                is GrammarQuizUiState.LoadError -> ErrorState(ErrorMapper.map(content.error), onRetry = viewModel::retryLoad)
                is GrammarQuizUiState.Rejected -> GrammarStatus(
                    stringResource(
                        if (content.error == ApiErrorType.VALIDATION_ERROR) R.string.grammar_quiz_rejected
                        else grammarGameError(content.error, R.string.grammar_quiz_rejected),
                    ),
                ) {
                    RoundPrimaryButton(stringResource(R.string.grammar_quiz_back_to_list), leave)
                }
                GrammarQuizUiState.ResultUnavailable -> GrammarStatus(
                    stringResource(R.string.grammar_quiz_result_unavailable),
                ) {
                    RoundPrimaryButton(stringResource(R.string.grammar_quiz_back_to_list), leave)
                }
                is GrammarQuizUiState.UnknownOutcome -> GrammarStatus(stringResource(R.string.grammar_quiz_unknown)) {
                    RoundPrimaryButton(stringResource(R.string.grammar_quiz_back_to_list), leave)
                }
                else -> Unit
            }
        }
    }

    if (showExit) {
        RoundExitDialog(
            onKeepLearning = { showExit = false },
            onLeave = {
                showExit = false
                leave()
            },
            title = stringResource(R.string.grammar_quiz_exit_title),
            body = stringResource(R.string.grammar_quiz_exit_body),
            keepLearningLabel = stringResource(R.string.grammar_game_stay),
            leaveLabel = stringResource(R.string.grammar_game_leave),
        )
    }
}

