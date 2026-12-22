package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.core.feedback.FeedbackEffect
import com.nhom21.english_learning_app.core.feedback.FeedbackEvent

import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.res.stringResource
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.ProgressPillMotionScope
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.features.review.LevelUnlockScreen
import com.nhom21.english_learning_app.features.review.RepairedItems
import com.nhom21.english_learning_app.features.review.Round5ResultScreen
import com.nhom21.english_learning_app.features.review.RoundResultActionGate
import com.nhom21.english_learning_app.features.review.CompletionPage
import com.nhom21.english_learning_app.features.review.RoundCompletionState
import com.nhom21.english_learning_app.features.review.TopicCompleteScreen
import com.nhom21.english_learning_app.features.round.components.LocalRoundQuestionImage
import com.nhom21.english_learning_app.features.round.components.Round5Artwork
import com.nhom21.english_learning_app.features.round.components.Round5Page
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.features.round.components.round5Colors
import com.nhom21.english_learning_app.ui.theme.LocalRoundColors
import kotlinx.coroutines.delay

/** Presentation only. The host supplies the current question and the existing round actions. */
internal data class Round5Actions(
    val onExit: () -> Unit,
    val onRetry: () -> Unit,
    val onStartRepair: () -> Unit,
    val onFinishRepair: () -> Unit,
    val onSelectOption: (String, String) -> Unit,
    val onCheckOption: (String) -> Unit,
    val onNextOption: (String) -> Unit,
    val onRetryOption: (String) -> Unit,
    val onSelectLeft: (String, String) -> Unit,
    val onSelectRight: (String, String) -> Unit,
    val onClearPairFeedback: (String, Long) -> Unit,
    val onNextMatchingQuestion: (String) -> Unit,
    val claimMatchingNotice: (String, Long) -> Boolean,
    val onToken: (String, String) -> Unit,
    val onText: (String, String) -> Unit,
    val onMode: (String) -> Unit,
    val onCheckApplication: (String) -> Unit,
    val onRetryAnswer: (String) -> Unit,
    val onNextApplication: (String) -> Unit,
    val onRetryPair: ((String) -> Unit)? = null,
)

internal data class Round5Milestones(
    val topicStars: Int? = null,
    val nextLevelName: String? = null,
    val onNextTopic: ((String) -> Unit)? = null,
    val onNextLevel: ((String) -> Unit)? = null,
    val state: RoundCompletionState? = null,
    val onContinue: ((CompletionPage) -> Unit)? = null,
    val onRetryData: (() -> Unit)? = null,
    val claimEffect: ((CompletionPage) -> Boolean)? = null,
)

@Composable
internal fun Round5Screen(
    roundId: String,
    state: Round5UiState,
    actions: Round5Actions,
    topicName: String? = null,
    previousStreak: Int? = null,
    milestones: Round5Milestones = Round5Milestones(),
    showIntro: Boolean = true,
    imageContent: @Composable (String, Modifier) -> Unit = { url, modifier -> RoundWordImage(url, modifier) },
    showMilestones: Boolean = true,
    allowReplay: Boolean = true,
) {
    var introDismissed by rememberSaveable(roundId, showIntro) { mutableStateOf(!showIntro) }
    val firstQuestionReady = state is Round5UiState.Question && !state.isRepair
    CompositionLocalProvider(
        LocalRoundColors provides round5Colors(),
        LocalRoundQuestionImage provides imageContent,
    ) {
        key(roundId, (state as? Round5UiState.Question)?.isRepair) {
            ProgressPillMotionScope {
                if (!introDismissed && firstQuestionReady) {
                    key(roundId) { Round5Intro(topicName, { introDismissed = true }, actions.onExit) }
                } else {
                    when (state) {
                        Round5UiState.Loading -> Round5ChoiceScreen(Round2UiState.Loading, actions)
                        Round5UiState.Empty -> RoundStatus(RoundMessage.Empty, actions.onExit, actions.onRetry)
                        Round5UiState.Locked -> RoundStatus(RoundMessage.Locked, actions.onExit, actions.onRetry)
                        Round5UiState.Exited -> Unit
                        is Round5UiState.Error -> RoundStatus(state.reason, actions.onExit, actions.onRetry)
                        is Round5UiState.Submitting -> Round5ChoiceScreen(Round2UiState.Submitting(state.error), actions)
                        is Round5UiState.RepairIntro -> Round5Repair(state.total, actions)
                        Round5UiState.InvalidRepairContent -> MistakeFixScreen(
                            0, actions.onStartRepair, actions.onFinishRepair, actions.onExit,
                            invalidContent = true, finalReview = true,
                        )
                        is Round5UiState.Completed -> key(roundId, state.resultId) {
                            Round5Completion(
                                state.result, state.repairedCount, state.repairTotal,
                                topicName, state.previousStreak ?: previousStreak, milestones, actions, showMilestones, allowReplay,
                            )
                        }
                        is Round5UiState.Question.Choice -> key(roundId, state.isRepair, state.state.question.id) {
                            Round5ChoiceScreen(state.state, actions)
                        }
                        is Round5UiState.Question.Matching -> Round3Screen(
                            state.state, actions.onSelectLeft, actions.onSelectRight, actions.onClearPairFeedback,
                            actions.onNextMatchingQuestion, actions.onStartRepair, actions.onFinishRepair,
                            actions.onRetry, actions.onExit, topicName = topicName,
                            claimNotice = actions.claimMatchingNotice, finalReview = true, imageContent = imageContent,
                            onRetryPair = actions.onRetryPair,
                        )
                        is Round5UiState.Question.Application -> key(roundId, state.isRepair, state.state.question.id) {
                            Round4Screen(
                                state.state, actions.onToken, actions.onText, actions.onMode, actions.onCheckApplication,
                                actions.onRetryAnswer, actions.onNextApplication, actions.onRetry, actions.onExit,
                                onFinishRepair = actions.onFinishRepair, finalReview = true, imageContent = imageContent,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Round5ChoiceScreen(state: Round2UiState, actions: Round5Actions) {
    val question = (state as? Round2UiState.Question)?.question
    val audio = key(question?.id, question?.audioUrl) { rememberRound1Audio(question?.audioUrl) }
    Round2Screen(
        state, actions.onSelectOption, actions.onCheckOption, actions.onNextOption,
        onAudio = { if (it == question?.id) audio.play() },
        onRetry = actions.onRetry, onExit = actions.onExit,
        onFinishRepair = actions.onFinishRepair, onRetryRepair = actions.onRetryOption,
        finalReview = true,
    )
}

@Composable
private fun Round5Repair(total: Int, actions: Round5Actions) {
    BackHandler(onBack = actions.onFinishRepair)
    MistakeFixScreen(total, actions.onStartRepair, actions.onFinishRepair, actions.onExit, invalidContent = total <= 0, finalReview = true)
}

@Composable
private fun Round5Intro(topicName: String?, onStart: () -> Unit, onExit: () -> Unit) {
    val start by rememberUpdatedState(onStart)
    val inspecting = LocalInspectionMode.current
    var started by rememberSaveable { mutableStateOf(false) }
    val startOnce = {
        if (!started) {
            started = true
            start()
        }
    }
    BackHandler(onBack = onExit)
    LaunchedEffect(inspecting) {
        if (!inspecting) {
            delay(1_500)
            startOnce()
        }
    }
    Round5Page(
        title = topicName?.takeIf { it.isNotBlank() }?.let { stringResource(R.string.round5_intro_topic, it) }
            ?: stringResource(R.string.round5_intro),
        actions = { RoundPrimaryButton(stringResource(R.string.round5_start), startOnce) },
    ) {
        Round5Artwork(OwlaExpression.Idle, chest = true)
    }
}

@Composable
private fun Round5Completion(
    result: RoundResult,
    repairedCount: Int,
    repairTotal: Int,
    topicName: String?,
    previousStreak: Int?,
    milestones: Round5Milestones,
    actions: Round5Actions,
    showMilestones: Boolean,
    allowReplay: Boolean,
) {
    val repaired = if (repairTotal > 0 && repairedCount in 0..repairTotal) RepairedItems(repairedCount, repairTotal) else null
    val unlocks = result.unlocks
    val levelId = unlocks.nextLevelId?.takeIf { it.isNotBlank() }
    val topicId = unlocks.nextTopicId?.takeIf { it.isNotBlank() }
    var localPage by rememberSaveable { mutableStateOf(CompletionPage.Result) }
    val controlled = milestones.state != null
    val page = milestones.state?.page ?: localPage
    FeedbackEffect(if (page != CompletionPage.Result) FeedbackEvent.Unlock else null, page)
    val gate = remember(page) { RoundResultActionGate() }
    val perform: (() -> Unit) -> Unit = { action -> if (controlled) action() else gate.run(action) }
    val exit = { perform(actions.onExit) }
    var celebration by rememberSaveable(page) { mutableStateOf<Boolean?>(null) }
    LaunchedEffect(page) {
        celebration = page != CompletionPage.Result && (milestones.claimEffect?.invoke(page) ?: true)
    }
    BackHandler(onBack = exit)
    when (page) {
        CompletionPage.Result -> Round5ResultScreen(
            result, repaired, previousStreak,
            onContinue = {
                perform {
                    when {
                        milestones.onContinue != null -> milestones.onContinue.invoke(page)
                        !showMilestones -> actions.onExit()
                        unlocks.topicCompleted -> localPage = CompletionPage.Topic
                        unlocks.levelCompleted || levelId != null -> localPage = CompletionPage.Level
                        else -> actions.onExit()
                    }
                }
            },
            onRetry = if (allowReplay) ({ perform(actions.onRetry) }) else null,
            onExit = exit,
        )
        CompletionPage.Topic -> TopicCompleteScreen(
            milestones.state?.topicName ?: topicName, milestones.state?.topicStars ?: milestones.topicStars, repaired,
            onNextTopic = milestones.onNextTopic?.let { open -> topicId?.let { id -> { perform { open(id) } } } },
            onBackToLesson = exit,
            onContinue = if (unlocks.levelCompleted || levelId != null) ({ perform {
                milestones.onContinue?.invoke(page) ?: run { localPage = CompletionPage.Level }
            } }) else null,
            data = milestones.state,
            onRetryData = milestones.onRetryData,
            celebration = celebration == true,
        )
        CompletionPage.Level -> LevelUnlockScreen(
            milestones.state?.levelName ?: milestones.nextLevelName,
            onNextLevel = milestones.onNextLevel?.let { open -> levelId?.let { id -> { perform { open(id) } } } },
            onBackToLesson = exit,
            completedLevel = unlocks.nextLevelId.isNullOrBlank(),
            data = milestones.state,
            onRetryData = milestones.onRetryData,
            celebration = celebration == true,
        )
    }
}
