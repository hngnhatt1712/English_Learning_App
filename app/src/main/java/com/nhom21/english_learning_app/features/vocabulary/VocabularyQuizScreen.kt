package com.nhom21.english_learning_app.features.vocabulary

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.FeedbackSheet
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.ProgressPillMotionScope
import com.nhom21.english_learning_app.core.ui.components.VocabularyAudioState
import com.nhom21.english_learning_app.domain.model.*
import com.nhom21.english_learning_app.features.round.*
import com.nhom21.english_learning_app.features.round.applicationMeaning
import com.nhom21.english_learning_app.features.round.components.*
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

/** One destination owns the quiz session, so rotation cannot fetch another question set. */
@Composable
internal fun VocabularyQuizRoute(
    onBack: () -> Unit,
    onLesson: () -> Unit,
    onSubmitted: (String) -> Unit,
    viewModel: VocabularyQuizViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    var confirmingExit by rememberSaveable { mutableStateOf(false) }
    var leaving by rememberSaveable { mutableStateOf(false) }
    val leave = { if (!leaving) { leaving = true; viewModel.leave(); onBack() } }
    val playing = state.phase in listOf(QuizPhase.PLAYING, QuizPhase.SUBMITTING, QuizPhase.SUBMIT_FAILED)
    BackHandler(enabled = playing) { confirmingExit = true }
    LaunchedEffect(state.result?.quizAttemptId) {
        viewModel.consumeSubmissionNotification()?.let(onSubmitted)
    }
    when (state.phase) {
        QuizPhase.SETUP -> VocabularyQuizSetupScreen(state, onBack, viewModel::selectTopic,
            viewModel::changeCount, viewModel::start, viewModel::loadTopics, onLesson)
        QuizPhase.PLAYING -> ProgressPillMotionScope {
            key(state.question?.id) {
                VocabularyQuizScreen(state, viewModel::selectOption, viewModel::toggleToken, viewModel::editText,
                    viewModel::toggleMode, viewModel::check, viewModel::continueQuiz, { confirmingExit = true })
            }
        }
        QuizPhase.SUBMITTING, QuizPhase.SUBMIT_FAILED -> RoundFrame(
            header = { QuizPageHeader { confirmingExit = true } },
            footer = { if (state.phase == QuizPhase.SUBMIT_FAILED) QuizAction(stringResource(R.string.quiz_return_practice), leave) },
        ) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 32.dp),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
                if (state.phase == QuizPhase.SUBMITTING) {
                    CircularProgressIndicator(color = roundColors().primaryFace)
                    Text(stringResource(R.string.quiz_submitting), style = OwlaType.h2, color = roundColors().ink)
                } else {
                    Text(stringResource(R.string.quiz_submit_failed), style = OwlaType.h1, color = roundColors().ink)
                    QuizError(state.error, state.invalidContent)
                    val failure = state.error
                    val rejected = when (failure?.httpStatus) {
                        401 -> failure.type == ApiErrorType.UNAUTHORIZED
                        403 -> failure.type == ApiErrorType.TOPIC_LOCKED || failure.type == ApiErrorType.FORBIDDEN
                        404 -> failure.type == ApiErrorType.NOT_FOUND
                        422 -> failure.type == ApiErrorType.VALIDATION_ERROR
                        else -> false
                    }
                    Text(stringResource(if (rejected) R.string.quiz_submit_rejected else R.string.quiz_submit_uncertain),
                        style = OwlaType.body, color = roundColors().ink)
                }
            }
        }
        QuizPhase.RESULT -> state.result?.let { VocabularyQuizResultScreen(it, leave, viewModel::tryAgain) }
    }
    if (confirmingExit) RoundExitDialog(
        onKeepLearning = { confirmingExit = false },
        onLeave = { confirmingExit = false; leave() },
        title = stringResource(R.string.quiz_leave_title),
        body = stringResource(if (state.phase in listOf(QuizPhase.SUBMITTING, QuizPhase.SUBMIT_FAILED)) R.string.quiz_leave_pending else R.string.quiz_leave_body),
        keepLearningLabel = stringResource(R.string.quiz_stay), leaveLabel = stringResource(R.string.quiz_leave),
    )
}

@Composable
internal fun VocabularyQuizScreen(
    state: VocabularyQuizUiState,
    onOption: (String, String) -> Unit,
    onToken: (String, String) -> Unit,
    onText: (String, String) -> Unit,
    onMode: (String) -> Unit,
    onCheck: (String) -> Unit,
    onContinue: (String) -> Unit,
    onClose: () -> Unit,
) {
    val question = state.question ?: return
    val colors = roundColors()
    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    val audio = rememberRound1Audio(question.audioUrl)
    val check = {
        if (state.editable && state.answer() != null) {
            focus.clearFocus(); keyboard?.hide(); onCheck(question.id)
        }
    }
    LaunchedEffect(state.feedback) { if (state.feedback != null) { focus.clearFocus(); keyboard?.hide() } }
    RoundFrame(header = {
        Row(verticalAlignment = Alignment.CenterVertically) {
            RoundCloseButton(onClose, description = stringResource(R.string.quiz_close))
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.quiz_header, state.index + 1, state.questions.size), style = OwlaType.h2, color = colors.accentInk)
                ProgressPill(completed = state.answers.size, total = state.questions.size, caption = null)
            }
        }
    }, footer = {
        val feedback = state.feedback
        if (feedback != null) {
            val correctPicture = (feedback.correctAnswer as? Answer.PictureChoice)?.let { correct ->
                (question.content as? QuestionContent.PictureChoice)?.options?.find { it.id == correct.optionId }?.imageUrl
            }
            val correctPictureLabel = stringResource(R.string.quiz_correct_picture)
            val pictureVisual: (@Composable () -> Unit)? = if (correctPicture == null) null else {
                { QuizImage(correctPicture, Modifier.fillMaxWidth().height(80.dp).semantics { contentDescription = correctPictureLabel }) }
            }
            FeedbackSheet(true, feedback.isCorrect, { onContinue(question.id) },
                correctAnswer = question.quizCorrectAnswerText(feedback.correctAnswer),
                answerVisual = pictureVisual,
                explanation = feedback.explanation,
                headingLabel = stringResource(if (feedback.isCorrect) R.string.quiz_correct else R.string.quiz_wrong),
                continueLabel = stringResource(R.string.quiz_continue), correctAnswerPrefix = stringResource(R.string.quiz_correct_prefix),
                explanationLabel = stringResource(R.string.quiz_explanation))
        } else Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            QuizError(state.error, state.invalidContent)
            QuizAction(stringResource(R.string.quiz_check), check, enabled = state.editable && state.answer() != null, loading = state.checking)
        }
    }) {
        val resources = LocalResources.current
        CompositionLocalProvider(LocalRoundQuestionImage provides { url, modifier -> QuizImage(url, modifier) }) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp)) {
                when (val content = question.content) {
                    is QuestionContent.MultipleChoice, is QuestionContent.PictureChoice -> {
                        val picture = content is QuestionContent.PictureChoice
                        val options = when (content) {
                            is QuestionContent.MultipleChoice -> content.options.map { Round2Option(it.id, label = it.text) }
                            is QuestionContent.PictureChoice -> content.options.map { Round2Option(it.id, imageUrl = it.imageUrl) }
                            else -> emptyList()
                        }
                        val correctId = when (val correct = state.feedback?.correctAnswer) {
                            is Answer.MultipleChoice -> correct.optionId
                            is Answer.PictureChoice -> correct.optionId
                            else -> null
                        }
                        Round2QuestionContent(Round2UiState.Question(
                            Round2Question(question.id, if (picture) Round2Variant.Picture else Round2Variant.Text,
                                question.prompt, options, imageUrl = question.imageUrl, audioUrl = question.audioUrl),
                            state.index + 1, state.questions.size, state.optionId,
                            state.feedback?.let { Round2Feedback(it.isCorrect, correctId) }, checking = !state.editable,
                        ), { onOption(question.id, it) }, audio::play,
                            instruction = stringResource(if (picture) R.string.quiz_choose_picture else R.string.quiz_choose_meaning),
                            preservePrompt = true, audioLabel = stringResource(R.string.quiz_play_audio),
                            pictureDescription = { resources.getString(R.string.quiz_picture_option, it) })
                    }
                    is QuestionContent.FillBlank, is QuestionContent.Translate -> {
                        val title = if (content is QuestionContent.FillBlank) R.string.quiz_fill_title
                            else if ((content as QuestionContent.Translate).direction == TranslationDirection.EN_TO_VI) R.string.quiz_translate_vi else R.string.quiz_translate_en
                        Text(stringResource(title), style = OwlaType.h2, color = colors.accentInk)
                        // Vietnamese meaning of the whole sentence; absent when no translation was authored.
                        question.applicationMeaning()?.let { Text(it, style = OwlaType.body, color = colors.ink) }
                        question.imageUrl?.let { QuizImage(it, Modifier.fillMaxWidth().height(112.dp)) }
                        val sentence = when (content) {
                            is QuestionContent.FillBlank -> {
                                val chosen = state.tokenIds.singleOrNull()?.toIntOrNull()?.let { content.wordBank?.getOrNull(it) }
                                if (chosen == null) content.sentence else content.sentence.replaceFirst("___", chosen)
                            }
                            is QuestionContent.Translate -> content.sourceText
                            else -> ""
                        }
                        Text(sentence, style = OwlaType.h1, color = colors.ink)
                        question.audioUrl?.let {
                            IconButton(audio::play, Modifier.size(48.dp)) {
                                Icon(Icons.AutoMirrored.Rounded.VolumeUp, stringResource(R.string.quiz_play_audio), tint = colors.accentInk)
                            }
                        }
                        Round4QuizInput(Round4UiState.Question(question, state.index + 1, state.questions.size,
                            keyboard = state.keyboard, draft = state.draft, selectedIds = state.tokenIds,
                            checking = state.checking, feedback = state.feedback), state.editable,
                            { onToken(question.id, it) }, { onText(question.id, it) }, check,
                            stringResource(R.string.quiz_answer), stringResource(R.string.quiz_word_bank))
                        if (content is QuestionContent.Translate) {
                            TextButton({ focus.clearFocus(); keyboard?.hide(); onMode(question.id) }, enabled = state.editable) {
                                Text(stringResource(if (state.keyboard) R.string.quiz_use_chips else R.string.quiz_keyboard), color = colors.accentInk)
                            }
                        }
                    }
                    else -> QuizError(null, invalidContent = true)
                }
                if (audio.state == VocabularyAudioState.Error) Text(stringResource(R.string.quiz_audio_error), style = OwlaType.caption, color = colors.ink)
            }
        }
    }
}
