package com.nhom21.english_learning_app.features.round

import androidx.activity.compose.BackHandler
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.core.navigation.RoundProgressRefresh
import com.nhom21.english_learning_app.core.navigation.LessonFocusTarget

@Composable
internal fun RoundRoute(
    onExit: () -> Unit,
    onSubmitted: () -> Unit,
    viewModel: RoundViewModel = hiltViewModel(),
    topicName: String? = null,
    isMatching: Boolean = false,
    isApplication: Boolean = false,
    isFinalReview: Boolean = false,
    roundId: String = "",
    applicationImage: @Composable (String, Modifier) -> Unit = { url, modifier -> RoundWordImage(url, modifier) },
    matchingImage: @Composable (String, Modifier) -> Unit = { url, modifier -> RoundWordImage(url, modifier) },
    onProgressChanged: (RoundProgressRefresh) -> Unit = {},
    onFlashcardsChanged: () -> Unit = {},
    onOpenLesson: (LessonFocusTarget) -> Unit = { onExit() },
) {
    var notifiedEvent by remember(viewModel) { mutableStateOf<String?>(null) }
    var notifiedFlashcardVersion by remember(viewModel) { mutableStateOf(0L) }
    val flashcardVersion by viewModel.flashcardChanges.collectAsStateWithLifecycle()
    val notifyFlashcards = {
        val latest = viewModel.flashcardChanges.value
        if (latest > notifiedFlashcardVersion) {
            notifiedFlashcardVersion = latest
            onFlashcardsChanged()
        }
    }
    LaunchedEffect(flashcardVersion) { notifyFlashcards() }
    val progress by viewModel.progressRefresh.collectAsStateWithLifecycle()
    val notifyIfSubmitted = {
        notifyFlashcards()
        viewModel.progressRefresh.value?.let { latest ->
            if (notifiedEvent != latest.eventId) {
                notifiedEvent = latest.eventId
                onProgressChanged(latest)
                onSubmitted()
            }
        }
        Unit
    }
    LaunchedEffect(progress) { notifyIfSubmitted() }
    var exiting by remember(viewModel) { mutableStateOf(false) }
    val exitOnce: () -> Unit = {
        if (!exiting) {
            exiting = true
            notifyIfSubmitted()
            onExit()
        }
    }
    val observed by viewModel.uiState.collectAsStateWithLifecycle()
    val replay by viewModel.replayState.collectAsStateWithLifecycle()
    RoundReplayDialog(replay, viewModel::retry, viewModel::dismissReplayError, exit = {
        viewModel.cancelReplay()
        if (isFinalReview) viewModel.leaveReview()
        exitOnce()
    })
    if (isFinalReview) {
        val completion by viewModel.completionState.collectAsStateWithLifecycle()
        val exitReview = {
            if (viewModel.leaveReview()) {
                notifyIfSubmitted()
                exitOnce()
            }
        }
        BackHandler(onBack = exitReview)
        LaunchedEffect(completion.destination?.eventId) {
            completion.destination?.let { target ->
                if (!exiting && viewModel.claimCompletionNavigation(target.eventId)) {
                    exiting = true
                    notifyIfSubmitted()
                    viewModel.leaveReview()
                    onOpenLesson(target)
                }
            }
        }
        val reviewState = observed.asFinalReview()
        val resultId = (reviewState as? Round5UiState.Completed)?.resultId
        Round5Screen(
            roundId = roundId,
            state = reviewState,
            topicName = topicName,
            showMilestones = true,
            allowReplay = true,
            milestones = Round5Milestones(
                state = completion.takeIf { it.resultId == resultId },
                onContinue = { page ->
                    resultId?.let { id ->
                        if (viewModel.hasCompletion(id)) viewModel.advanceCompletion(id, page) else exitReview()
                    }
                },
                onRetryData = { resultId?.let { viewModel.retryCompletion(it) } },
                onNextTopic = { resultId?.let { viewModel.openCompletionTopic(it) } },
                onNextLevel = { resultId?.let { viewModel.openCompletionLevel(it) } },
                claimEffect = { page -> resultId?.let { viewModel.claimCompletionEffect(it, page) } == true },
            ),
            actions = Round5Actions(
                onExit = exitReview,
                onRetry = viewModel::retry,
                onStartRepair = viewModel::startRoundRepair,
                onFinishRepair = viewModel::finishRoundRepair,
                onSelectOption = viewModel::selectOption,
                onCheckOption = viewModel::checkOption,
                onNextOption = viewModel::nextQuestion,
                onRetryOption = viewModel::retryRepairChoice,
                onSelectLeft = viewModel::selectMatchingLeft,
                onSelectRight = viewModel::selectMatchingRight,
                onClearPairFeedback = viewModel::acknowledgeMatchingFeedback,
                onNextMatchingQuestion = viewModel::nextMatchingQuestion,
                claimMatchingNotice = viewModel::claimMatchingNotice,
                onRetryPair = viewModel::retryReviewPair,
                onToken = viewModel::selectApplicationToken,
                onText = viewModel::typeApplicationAnswer,
                onMode = viewModel::toggleApplicationKeyboard,
                onCheckApplication = viewModel::checkApplicationAnswer,
                onRetryAnswer = viewModel::retryApplicationAnswer,
                onNextApplication = viewModel::nextApplicationQuestion,
            ),
        )
        return
    }
    val state = if (isApplication) {
        when (observed) {
            Round1UiState.Loading -> Round4UiState.Loading
            Round1UiState.Error -> Round4UiState.Message(RoundMessage.LoadFailed)
            else -> observed
        }
    } else if (isMatching) {
        when (observed) {
            Round1UiState.Loading -> Round3UiState.Loading
            Round1UiState.Error -> Round3UiState.LoadError
            else -> observed
        }
    } else observed
    when (val current = state) {
        is Round5UiState -> RoundStatus(RoundMessage.Unsupported, onExit, viewModel::retry)
        RoundRepairUiState.InvalidContent -> MistakeFixScreen(
            0, {}, viewModel::finishRoundRepair, viewModel::finishRoundRepair, invalidContent = true,
        )
        Round1UiState.Locked -> RoundStatus(RoundMessage.Locked, onExit, viewModel::retry)
        Round1UiState.Error -> RoundStatus(RoundMessage.LoadFailed, onExit, viewModel::retry)
        is Round1UiState -> Round1ContentRoute(current, exitOnce, viewModel)
        is Round3UiState -> Round3Screen(
            state = current,
            onSelectLeft = viewModel::selectMatchingLeft,
            onSelectRight = viewModel::selectMatchingRight,
            onClearFeedback = viewModel::acknowledgeMatchingFeedback,
            claimNotice = viewModel::claimMatchingNotice,
            onNext = viewModel::nextMatchingQuestion,
            onStartRepair = viewModel::startMatchingRepair,
            onFinishRepair = viewModel::finishMatchingRepair,
            onRetry = viewModel::retry,
            topicName = topicName,
            imageContent = matchingImage,
            onExit = {
                viewModel.leaveMatching()
                exitOnce()
            },
        )
        is Round4UiState -> Round4Screen(
            state = current,
            onToken = viewModel::selectApplicationToken,
            onText = viewModel::typeApplicationAnswer,
            onMode = viewModel::toggleApplicationKeyboard,
            onCheck = viewModel::checkApplicationAnswer,
            onRetryAnswer = viewModel::retryApplicationAnswer,
            onNext = viewModel::nextApplicationQuestion,
            imageContent = applicationImage,
            onRetry = viewModel::retry,
            onStartRepair = viewModel::startRoundRepair,
            onFinishRepair = viewModel::finishRoundRepair,
            onExit = {
                viewModel.leaveApplication()
                exitOnce()
            },
        )
        is Round2UiState -> {
            val question = (current as? Round2UiState.Question)?.question
            val audio = key(question?.id) { rememberRound1Audio(question?.audioUrl) }
            Round2Screen(
                state = current, onSelect = viewModel::selectOption, onCheck = viewModel::checkOption,
                onNext = viewModel::nextQuestion, onAudio = { if (it == question?.id) audio.play() },
                onRetry = viewModel::retry, onExit = {
                    viewModel.leaveRecognition()
                    exitOnce()
                },
                onStartRepair = viewModel::startRoundRepair,
                onFinishRepair = viewModel::finishRoundRepair,
                onRetryRepair = viewModel::retryRepairChoice,
            )
        }
    }
}

private fun RoundUiState.asFinalReview(): Round5UiState = when (this) {
    is Round5UiState -> this
    is Round2UiState.Question -> Round5UiState.Question.Choice(this)
    is Round3UiState.Question -> Round5UiState.Question.Matching(this)
    is Round4UiState.Question -> Round5UiState.Question.Application(this)
    Round1UiState.Loading -> Round5UiState.Loading
    Round1UiState.Locked -> Round5UiState.Locked
    Round1UiState.Error -> Round5UiState.Error()
    is Round2UiState.Message -> Round5UiState.Error(reason)
    is Round4UiState.Message -> Round5UiState.Error(reason)
    else -> Round5UiState.Error(RoundMessage.Unsupported)
}

@Composable
private fun Round1ContentRoute(state: Round1UiState, onExit: () -> Unit, viewModel: RoundViewModel) {
    val learning = state as? Round1UiState.Learning
    val audio = key(learning?.word?.id, learning?.word?.audioUrl) {
        rememberRound1Audio(learning?.word?.audioUrl)
    }

    Round1Screen(
        state = learning?.copy(audio = audio.state) ?: state,
        onCardAction = { id, action ->
            audio.stop()
            viewModel.swipe(id, action)
        },
        onUndo = viewModel::undo,
        onAudio = { if (it == learning?.word?.id) audio.play() },
        onFinish = viewModel::finish,
        onRetry = viewModel::retry,
        onExit = onExit,
        onContinue = onExit,
        imageContent = { url -> RoundWordImage(url) },
        claimSwipeDemo = viewModel::claimSwipeDemo,
        feedbackManaged = true
    )
}
