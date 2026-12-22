package com.nhom21.english_learning_app.features.round


import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.TextButton
import androidx.compose.material3.Snackbar
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.EmptyState
import com.nhom21.english_learning_app.core.ui.components.FeedbackSheet
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.ProgressPillMotionScope
import com.nhom21.english_learning_app.core.ui.components.ProgressPillTone
import com.nhom21.english_learning_app.features.round.components.MatchingExitDialog
import com.nhom21.english_learning_app.features.round.components.Round5Header
import com.nhom21.english_learning_app.features.review.RoundResultScreen
import com.nhom21.english_learning_app.features.review.RoundResultDetails
import com.nhom21.english_learning_app.features.review.presentation
import com.nhom21.english_learning_app.features.round.components.Round2QuestionContent
import com.nhom21.english_learning_app.features.round.components.Round2OptionImage
import com.nhom21.english_learning_app.features.round.components.RoundExitDialog
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.features.round.components.RoundHeading
import com.nhom21.english_learning_app.features.round.components.RoundLoadingScreen
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.roundColors
import com.nhom21.english_learning_app.ui.theme.OwlaType

@Composable
internal fun Round2Screen(
    state: Round2UiState,
    onSelect: (questionId: String, optionId: String) -> Unit,
    onCheck: (questionId: String) -> Unit,
    onNext: (questionId: String) -> Unit,
    onAudio: (questionId: String) -> Unit,
    onRetry: () -> Unit,
    onExit: () -> Unit,
    modifier: Modifier = Modifier,
    onStartRepair: () -> Unit = {},
    onFinishRepair: () -> Unit = {},
    onRetryRepair: (String) -> Unit = {},
    finalReview: Boolean = false,
) {
    var confirmExit by rememberSaveable { mutableStateOf(false) }
    var leaving by remember { mutableStateOf(false) }
    val repairing = state is Round2UiState.RepairIntro || (state is Round2UiState.Question && state.repair != null)

    fun leave() {
        if (leaving) return
        leaving = true
        confirmExit = false
        onExit()
    }

    val requestExit = { if (!leaving) confirmExit = true }
    val exitVisible = confirmExit && state !is Round2UiState.Completed
    BackHandler(enabled = !exitVisible && !leaving && state != Round2UiState.Exited) {
        if (state is Round2UiState.Completed) leave() else requestExit()
    }

    Box(modifier.fillMaxSize().background(roundColors().background).safeDrawingPadding()) {
        when (state) {
            Round2UiState.Exited -> Unit
            is Round2UiState.RepairIntro -> MistakeFixScreen(state.total, onStartRepair, onFinishRepair, requestExit)
            Round2UiState.Loading -> RoundLoadingScreen(requestExit, mascot = R.drawable.ic_owla_loading)
            is Round2UiState.Question -> {
                if (state.total <= 0) {
                    RoundStatus(RoundMessage.Empty, ::leave, onRetry)
                } else {
                    ProgressPillMotionScope {
                        key(state.question.id) {
                            Round2QuestionScreen(
                                state = state,
                                onSelect = { onSelect(state.question.id, it) },
                                onCheck = { onCheck(state.question.id) },
                                onNext = { onNext(state.question.id) },
                                onAudio = { onAudio(state.question.id) },
                                onExit = requestExit,
                                onRetryRepair = { onRetryRepair(state.question.id) },
                                finalReview = finalReview,
                            )
                        }
                    }
                }
            }
            is Round2UiState.Message -> RoundStatus(state.reason, ::leave, onRetry)
            is Round2UiState.Submitting -> {
                if (state.error == null) {
                    RoundLoadingScreen(requestExit, message = stringResource(R.string.round2_submitting))
                } else {
                    RoundStatusContent(stringResource(if (state.error == ApiErrorType.VALIDATION_ERROR) R.string.round2_submit_invalid else state.error.round2ErrorMessage()), ::leave, onRetry)
                }
            }
            is Round2UiState.Completed -> Round2Completion(state, onRetry, ::leave, onStartRepair)
        }
    }

    if (exitVisible) {
        if (repairing) MatchingExitDialog(true, { confirmExit = false }, {
            confirmExit = false
            onFinishRepair()
        }) else RoundExitDialog(
            onKeepLearning = { confirmExit = false },
            onLeave = ::leave,
        )
    }
}

@Composable
private fun Round2QuestionScreen(
    state: Round2UiState.Question,
    onSelect: (String) -> Unit,
    onCheck: () -> Unit,
    onNext: () -> Unit,
    onAudio: () -> Unit,
    onExit: () -> Unit,
    onRetryRepair: () -> Unit,
    finalReview: Boolean,
) {
    val feedback = state.feedback
    val correctIndex = state.question.options.indexOfFirst { it.id == feedback?.correctOptionId }
    val correctOption = state.question.options.getOrNull(correctIndex)
    val hasCorrectImage = state.question.variant == Round2Variant.Picture &&
        (correctOption?.imageRes != null || !correctOption?.imageUrl.isNullOrBlank())
    val correctAnswer = correctOption?.label?.takeIf { it.isNotBlank() }
        ?: if (hasCorrectImage) stringResource(R.string.round2_picture_option, correctIndex + 1) else null

    RoundFrame(
        header = {
            val repair = state.repair
            val repairCaption = repair?.let { stringResource(R.string.round_repair_progress, it.repairedCount, it.total) }
            if (finalReview) {
                Round5Header(
                    state.number, state.total, state.savedStars, onExit, repairCaption,
                    completed = repair?.repairedCount ?: (state.number - 1),
                    progressTotal = repair?.total ?: state.total,
                )
            } else {
                RoundHeading(stringResource(if (repair != null) R.string.round_repair_title else R.string.round2_title), subtitle = null, onExit = onExit)
                ProgressPill(
                    completed = repair?.repairedCount ?: (state.number - 1),
                    total = repair?.total ?: state.total,
                    caption = repairCaption ?: stringResource(R.string.round2_question_number, state.number, state.total),
                    stars = state.savedStars,
                    tone = if (repair == null) ProgressPillTone.Primary else ProgressPillTone.Secondary,
                )
            }
        },
        footer = {
            FeedbackSheet(
                visible = feedback != null,
                isCorrect = feedback?.isCorrect == true,
                onContinue = if (state.repair != null && feedback?.isCorrect == false) onRetryRepair else onNext,
                neutralFeedback = state.repair != null,
                continueLabel = if (state.repair != null && feedback?.isCorrect == false) stringResource(R.string.round_retry) else null,
                correctAnswer = correctAnswer,
                answerVisual = if (hasCorrectImage && correctOption != null) {
                    { Round2OptionImage(correctOption, Modifier.size(56.dp)) }
                } else null,
            )
            if (feedback == null) {
                Round2CheckActions(state, onCheck, onNext)
            }
        },
    ) {
        Round2QuestionContent(
            state = state,
            onSelect = onSelect,
            onAudio = onAudio,
            modifier = Modifier.verticalScroll(rememberScrollState()).padding(vertical = 12.dp),
            finalReview = finalReview,
        )
    }
}

@Composable
private fun Round2CheckActions(state: Round2UiState.Question, onCheck: () -> Unit, onNext: () -> Unit) {
    val colors = roundColors()
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        state.checkError?.let { error ->
            Snackbar(
                modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                action = { TextButton(onClick = onCheck) { Text(stringResource(R.string.round_retry)) } },
            ) {
                Text(stringResource(error.round2ErrorMessage()))
            }
        }
        if (state.repair == null && state.networkFailures >= 2 && state.checkError == ApiErrorType.NETWORK) {
            RoundNeutralButton(stringResource(R.string.round2_skip_feedback), onNext)
        }
        RoundPrimaryButton(
            stringResource(if (state.checking) R.string.round2_checking else R.string.round2_check),
            onCheck,
            enabled = state.selectedOptionId != null && !state.checking,
            neutralWhenDisabled = true,
            leadingIcon = if (state.checking) {
                { CircularProgressIndicator(Modifier.size(20.dp), color = colors.ink, strokeWidth = 2.dp) }
            } else null,
        )
    }
}

@Composable
private fun Round2Completion(state: Round2UiState.Completed, onRetry: () -> Unit, onExit: () -> Unit, onRepair: () -> Unit) {
    val result = state.result
    val passed = result?.passed ?: state.passed
    RoundResultScreen(
        resultId = state.resultId,
        passed = passed,
        summary = stringResource(R.string.round2_result, result?.correctCount ?: state.correctCount, result?.totalQuestions ?: state.total),
        stars = result?.stars ?: state.stars,
        actionLabel = stringResource(if (passed) R.string.round_back_to_lesson else R.string.round_retry),
        onAction = if (passed) onExit else onRetry,
        details = {
            if (result != null) {
                RoundResultDetails(result.presentation(state.repairedCount, state.repairTotal), showCounts = false)
            } else {
                if (state.repairTotal > 0) {
                    Text(stringResource(R.string.round_repair_progress, state.repairedCount, state.repairTotal),
                        style = OwlaType.body, color = roundColors().ink)
                }
                state.scorePercent?.let {
                    Text(stringResource(if (state.passed) R.string.round2_passed else R.string.round2_failed, it),
                        style = OwlaType.h2, color = roundColors().ink)
                }
                state.streak?.let {
                    Text(stringResource(R.string.round2_streak, it.current), style = OwlaType.body, color = roundColors().ink)
                }
                state.unlocks?.let {
                    val label = when {
                        it.levelCompleted || it.nextLevelId != null -> R.string.round2_level_progress
                        it.topicCompleted || it.nextTopicId != null -> R.string.round2_topic_progress
                        it.nextRoundId != null -> R.string.round2_round_unlocked
                        else -> null
                    }
                    if (label != null) Text(stringResource(label), style = OwlaType.body, color = roundColors().ink)
                }
            }
            if (state.repairedCount < state.repairTotal) TextButton(onClick = onRepair) {
                Text(stringResource(R.string.round3_repair_action))
            }
        },
        secondaryAction = when {
            !passed -> ({ RoundNeutralButton(stringResource(R.string.round_back_to_lesson), onExit) })
            (result?.stars ?: state.stars) < 3 -> ({ RoundNeutralButton(stringResource(R.string.round5_retry_stars), onRetry) })
            else -> null
        },
    )
}

private fun ApiErrorType.round2ErrorMessage() = if (this == ApiErrorType.VALIDATION_ERROR) {
    R.string.round2_invalid_answer
} else ErrorMapper.map(this).message

@Composable
internal fun RoundStatus(reason: RoundMessage, onExit: () -> Unit, onRetry: () -> Unit) {
    val message = when (reason) {
        RoundMessage.Empty -> R.string.round2_empty
        RoundMessage.Locked -> R.string.round_locked
        RoundMessage.UpdateRequired -> R.string.round2_update
        RoundMessage.Unsupported -> R.string.round2_unsupported
        RoundMessage.InvalidContent -> R.string.round2_invalid_content
        RoundMessage.LoadFailed -> R.string.round2_load_failed
    }
    val retryable = reason == RoundMessage.LoadFailed || reason == RoundMessage.InvalidContent
    if (reason == RoundMessage.Empty) {
        Box(
            Modifier.fillMaxSize().background(roundColors().background).safeDrawingPadding().padding(24.dp),
            contentAlignment = Alignment.Center,
        ) {
            EmptyState(stringResource(message), actionLabel = stringResource(R.string.round_back_to_lesson), onAction = onExit)
        }
    } else {
        RoundStatusContent(stringResource(message), onExit, onRetry.takeIf { retryable })
    }
}

@Composable
internal fun RoundStatusContent(message: String, onExit: () -> Unit, onRetry: (() -> Unit)?) {
    Column(
        modifier = Modifier.fillMaxSize().background(roundColors().background).safeDrawingPadding().padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
    ) {
        ErrorState(
            ErrorMapper.map(ApiErrorType.UNKNOWN),
            message = message,
            onRetry = onRetry,
            secondaryLabel = stringResource(R.string.round_back_to_lesson),
            onSecondary = onExit,
        )
    }
}
