package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.core.feedback.FeedbackEffect
import com.nhom21.english_learning_app.core.feedback.FeedbackEvent

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.progressSemantics
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalInspectionMode
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.answerFeedbackMotion
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaMotionActive
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaSystemMotionEnabled
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.core.ui.components.WordChip
import com.nhom21.english_learning_app.core.ui.components.WordChipColors
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.ProgressPillMotionScope
import com.nhom21.english_learning_app.core.ui.components.ProgressPillTone
import com.nhom21.english_learning_app.features.round.components.MatchingExitDialog
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.TranslationDirection
import com.nhom21.english_learning_app.features.review.RoundResultScreen
import com.nhom21.english_learning_app.features.review.RoundResultDetails
import com.nhom21.english_learning_app.features.review.presentation
import com.nhom21.english_learning_app.features.round.components.Round5Header
import com.nhom21.english_learning_app.features.round.components.RoundCloseButton
import com.nhom21.english_learning_app.features.round.components.RoundExitDialog
import com.nhom21.english_learning_app.features.round.components.RoundLoadingScreen
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.LocalRoundColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.RoundColors
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.roundColors

private val LocalApplicationReviewColors = staticCompositionLocalOf<RoundColors?> { null }

private val Round4Cream = Color(0xFFFCF9F0)
private val Round4Teal = Color(0xFF007C72)
private val Round4TealBase = Color(0xFF006158)
private val Round4TealInk = Color(0xFF005E57)
private val Round4Ink = Color(0xFF183439)
private val Round4Muted = Color(0xFF4F6766)
private val Round4Mint = Color(0xFFE7F3EB)
private val Round4MintBorder = Color(0xFFC9DFD2)
private val Round4PromptColor = Color(0xFFF4EEDD)
private val Round4ChipBorder = Color(0xFFD8D2C1)
private val Round4Success = Color(0xFF226747)
private val Round4Danger = Color(0xFF9A4242)
private val Round4FeedbackGreen = Color(0xFFE8F5EA)
private val Round4FeedbackRed = Color(0xFFF8E9E4)
private val Round4Light = RoundColors(
    background = Color(0xFFEAF4F3),
    surface = Color.White,
    ink = Round4Ink,
    accentInk = Round4TealInk,
    border = Round4MintBorder,
    primaryFace = Round4Teal,
    primaryBase = Round4TealBase,
    primaryLabel = Color.White,
    successInk = Round4Success,
    dangerInk = Round4Danger,
)

@Composable
internal fun Round4Screen(
    state: Round4UiState,
    onToken: (String, String) -> Unit,
    onText: (String, String) -> Unit,
    onMode: (String) -> Unit,
    onCheck: (String) -> Unit,
    onRetryAnswer: (String) -> Unit,
    onNext: (String) -> Unit,
    onRetry: () -> Unit,
    onExit: () -> Unit,
    imageContent: @Composable (String, Modifier) -> Unit = { url, modifier -> RoundWordImage(url, modifier) },
    onStartRepair: () -> Unit = {},
    onFinishRepair: () -> Unit = {},
    finalReview: Boolean = false,
) {
    var confirmExit by rememberSaveable { mutableStateOf(false) }
    val repairing = state is Round4UiState.RepairIntro || (state is Round4UiState.Question && state.repair != null)
    BackHandler(enabled = !confirmExit && state != Round4UiState.Exited) {
        if (state is Round4UiState.Completed || state is Round4UiState.Message) onExit()
        else confirmExit = true
    }
    val reviewColors = if (finalReview) roundColors() else null
    CompositionLocalProvider(
        LocalApplicationReviewColors provides reviewColors,
        LocalRoundColors provides (reviewColors ?: Round4Light),
    ) {
        when (state) {
            Round4UiState.Exited -> Unit
            is Round4UiState.RepairIntro -> MistakeFixScreen(state.total, onStartRepair, onFinishRepair, { confirmExit = true })
            Round4UiState.Loading -> Box(Modifier.fillMaxSize().background(Round4Light.background).safeDrawingPadding()) {
                RoundLoadingScreen(
                    onRequestExit = { confirmExit = true },
                    description = stringResource(R.string.round4_loading),
                    mascot = R.drawable.owla_mascot,
                )
            }
            is Round4UiState.Question -> ProgressPillMotionScope {
                key(state.question.id) {
                    val id = state.question.id
                    Round4Question(
                        state,
                        onToken = { onToken(id, it) },
                        onText = { onText(id, it) },
                        onMode = { onMode(id) },
                        onCheck = { onCheck(id) },
                        onRetryAnswer = { onRetryAnswer(id) },
                        onNext = { onNext(id) },
                        onExit = { confirmExit = true },
                        imageContent = imageContent,
                        finalReview = finalReview,
                    )
                }
            }
            is Round4UiState.Message -> RoundStatus(state.reason, onExit, onRetry)
            is Round4UiState.Submitting -> if (state.error == null) {
                Box(Modifier.fillMaxSize().background(Round4Light.background).safeDrawingPadding()) {
                    RoundLoadingScreen(
                        onRequestExit = { confirmExit = true },
                        message = stringResource(R.string.round2_submitting),
                        description = "",
                        mascot = R.drawable.owla_mascot,
                    )
                }
            } else {
                RoundStatusContent(stringResource(R.string.round3_submit_error_body), onExit, onRetry)
            }
            is Round4UiState.Completed -> {
                val result = state.result
                RoundResultScreen(
                    resultId = state.resultId,
                    passed = result.passed,
                    summary = stringResource(if (result.passed) R.string.round3_passed else R.string.round3_failed),
                    stars = result.stars,
                    actionLabel = stringResource(if (result.passed) R.string.round_back_to_lesson else R.string.round_retry),
                    onAction = if (result.passed) onExit else onRetry,
                    details = {
                        RoundResultDetails(result.presentation(state.repairedCount, state.repairTotal), ink = Round4Ink)
                        if (state.repairedCount < state.repairTotal) TextButton(onClick = onStartRepair) {
                            Text(stringResource(R.string.round3_repair_action), color = Round4TealInk)
                        }
                    },
                    secondaryAction = when {
                        !result.passed -> ({ RoundNeutralButton(stringResource(R.string.round_back_to_lesson), onExit) })
                        result.stars < 3 -> ({ RoundNeutralButton(stringResource(R.string.round5_retry_stars), onRetry) })
                        else -> null
                    },
                )
            }
        }

        if (confirmExit && state !is Round4UiState.Completed && state !is Round4UiState.Message && state != Round4UiState.Exited) {
            if (repairing) MatchingExitDialog(true, { confirmExit = false }, {
                confirmExit = false
                onFinishRepair()
            }) else RoundExitDialog(onKeepLearning = { confirmExit = false }, onLeave = onExit)
        }
    }
}

@Composable
private fun Round4Question(
    state: Round4UiState.Question,
    onToken: (String) -> Unit,
    onText: (String) -> Unit,
    onMode: () -> Unit,
    onCheck: () -> Unit,
    onRetryAnswer: () -> Unit,
    onNext: () -> Unit,
    onExit: () -> Unit,
    imageContent: @Composable (String, Modifier) -> Unit,
    finalReview: Boolean,
) {
    val content = state.question.content
    val reviewColors = LocalApplicationReviewColors.current
    val feedback = state.feedback
    val motionEnabled = rememberOwlaSystemMotionEnabled()
    FeedbackEffect(
        feedback?.let {
            if (state.repair != null) {
                if (it.isCorrect) FeedbackEvent.RepairCorrect else FeedbackEvent.RepairWrong
            } else if (it.isCorrect) FeedbackEvent.Correct else FeedbackEvent.Wrong
        },
        "${state.question.id}/${feedback != null}/${state.repair != null}",
    )
    val editable = !state.checking && feedback == null
    val canCheck = editable && state.answer() != null
    val focusManager = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    val feedbackRequester = remember { BringIntoViewRequester() }
    val inspecting = LocalInspectionMode.current
    val imeVisible = WindowInsets.ime.getBottom(LocalDensity.current) > 0
    LaunchedEffect(feedback) {
        if (feedback != null && !inspecting) {
            withFrameNanos { }
            feedbackRequester.bringIntoView()
        }
    }
    val check = {
        if (canCheck) {
            focusManager.clearFocus()
            keyboard?.hide()
            onCheck()
        }
    }
    val title = when (content) {
        is QuestionContent.FillBlank -> if (finalReview) R.string.round5_fill_title else R.string.round4_fill_title
        is QuestionContent.Translate -> if (finalReview) R.string.round5_translate_title else R.string.round4_translate_title
        else -> if (finalReview) R.string.round5_order_title else R.string.round4_order_title
    }
    val hint = when (content) {
        is QuestionContent.FillBlank -> if (state.keyboard) R.string.round4_fill_type else R.string.round4_fill_select
        is QuestionContent.Translate -> when {
            content.direction == TranslationDirection.EN_TO_VI && state.keyboard -> R.string.round4_translate_type_vi
            content.direction == TranslationDirection.EN_TO_VI -> R.string.round4_translate_select_vi
            state.keyboard -> R.string.round4_translate_type
            else -> R.string.round4_translate_select
        }
        else -> R.string.round4_order_hint
    }
    Box(
        Modifier.fillMaxSize().background(reviewColors?.background ?: Round4Cream).safeDrawingPadding().imePadding(),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(Modifier.widthIn(max = 520.dp).fillMaxSize().padding(horizontal = 22.dp, vertical = 10.dp)) {
            if (finalReview) {
                val repair = state.repair
                Round5Header(
                    state.number, state.total, repair?.stars ?: state.savedStars, onExit,
                    repairCaption = repair?.let { stringResource(R.string.round_repair_progress, it.repairedCount, it.total) },
                    completed = repair?.repairedCount ?: (state.number - 1),
                    progressTotal = repair?.total ?: state.total,
                )
            } else {
                Round4Header(state.number, state.total, onExit, compact = imeVisible, repair = state.repair, savedStars = state.savedStars)
            }
            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        stringResource(title), Modifier.semantics { heading() },
                        style = if (finalReview) OwlaType.h2 else OwlaType.h1,
                        color = reviewColors?.accentInk ?: Round4Ink,
                    )
                    if (!finalReview || !state.keyboard || content is QuestionContent.Translate) {
                        Text(stringResource(hint), style = OwlaType.caption, color = reviewColors?.ink ?: Round4Muted)
                    }
                }
                val image = state.question.imageUrl?.takeIf { it.isNotBlank() }
                state.question.applicationMeaning()?.let { Round4Prompt(it) }
                if (image != null) {
                    val imageLabel = stringResource(R.string.round4_illustration)
                    val imageHeight = when {
                        finalReview && imeVisible -> 64.dp
                        finalReview -> 96.dp
                        imeVisible -> 80.dp
                        else -> 132.dp
                    }
                    Row(
                        Modifier.fillMaxWidth().height(imageHeight)
                            .semantics { contentDescription = imageLabel }
                            .background(reviewColors?.let { lerp(it.surface, it.primaryFace, 0.12f) } ?: Round4Mint, RoundedCornerShape(18.dp)),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterHorizontally),
                    ) {
                        imageContent(image, Modifier.fillMaxSize().padding(8.dp))
                    }
                }
                when (content) {
                    is QuestionContent.FillBlank -> {
                        val word = state.tokens.firstOrNull { it.id == state.selectedIds.firstOrNull() }?.text
                        AnimatedContent(
                            targetState = word,
                            transitionSpec = {
                                if (motionEnabled) {
                                    (slideInVertically(spring(stiffness = Spring.StiffnessMedium)) { it / 4 } + fadeIn())
                                        .togetherWith(slideOutVertically { -it / 4 } + fadeOut())
                                } else fadeIn().togetherWith(fadeOut())
                            },
                            label = "FillBlankWordChange",
                        ) { selectedWord ->
                            val sentence = if (selectedWord == null) content.sentence else content.sentence.replaceFirst(
                                BlankMarker, Regex.escapeReplacement(selectedWord),
                            )
                            Round4Prompt(sentence, plain = finalReview)
                        }
                    }
                    is QuestionContent.Translate -> Round4Prompt(
                        if (!finalReview && content.direction == TranslationDirection.VI_TO_EN) "🇻🇳  ${content.sourceText}" else content.sourceText
                    )
                    else -> Unit
                }
                Column(
                    Modifier.then(answerFeedbackMotion(state.question.id, feedback?.isCorrect, neutral = state.repair != null)),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    if (state.keyboard) {
                        Round4TextInput(state, editable, onText, check)
                    } else {
                        if (content !is QuestionContent.FillBlank) {
                            Round4AnswerTray(state, editable, onToken)
                        }
                        if (feedback == null || content is QuestionContent.FillBlank) {
                            Round4WordBank(state, editable, onToken)
                        }
                    }
                }
                if (content is QuestionContent.Translate && editable) {
                    TextButton(
                        onClick = {
                            if (state.keyboard) {
                                focusManager.clearFocus()
                                keyboard?.hide()
                            }
                            onMode()
                        },
                    ) {
                        Text(
                            stringResource(if (state.keyboard) R.string.round4_chip_mode else R.string.round4_keyboard_mode),
                            color = reviewColors?.accentInk ?: Round4TealInk, style = OwlaType.caption,
                        )
                    }
                }
                if (feedback != null) {
                    Round4Feedback(
                        feedback.isCorrect, content is QuestionContent.SentenceOrder,
                        state.correctAnswerText(), feedback.explanation,
                        Modifier.bringIntoViewRequester(feedbackRequester),
                        repairing = state.repair != null,
                    )
                }
            }

            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (feedback != null) {
                    Round4Button(
                        label = stringResource(if (feedback.isCorrect) R.string.round3_continue else R.string.round_retry),
                        onClick = if (feedback.isCorrect) onNext else onRetryAnswer,
                        danger = !feedback.isCorrect && state.repair == null,
                    )
                    if (!feedback.isCorrect && state.repair == null) {
                        TextButton(onClick = onNext, modifier = Modifier.align(Alignment.CenterHorizontally)) {
                            Text(stringResource(R.string.round3_continue), color = reviewColors?.accentInk ?: Round4TealInk)
                        }
                    }
                } else {
                    state.error?.let {
                        Text(
                            stringResource(
                                if (it == ApiErrorType.NETWORK) R.string.round2_network_error
                                else R.string.round2_request_failed
                            ),
                            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                            color = if (state.repair == null) reviewColors?.dangerInk ?: Round4Danger else reviewColors?.ink ?: Round4Muted,
                            style = OwlaType.caption,
                        )
                    }
                    Round4Button(
                        stringResource(if (state.checking) R.string.round2_checking else if (finalReview) R.string.round2_check else R.string.round4_check),
                        check, enabled = canCheck, checking = state.checking,
                    )
                }
            }
        }
    }
}

/** Reuse Round 4 input controls without its Round scoring, repair, or navigation. */
@Composable
internal fun Round4QuizInput(
    state: Round4UiState.Question,
    editable: Boolean,
    onToken: (String) -> Unit,
    onText: (String) -> Unit,
    onCheck: () -> Unit,
    answerLabel: String,
    wordBankLabel: String,
) {
    CompositionLocalProvider(LocalApplicationReviewColors provides roundColors()) {
        Column(
            answerFeedbackMotion(state.question.id, state.feedback?.isCorrect),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (state.keyboard) Round4TextInput(state, editable, onText, onCheck, answerLabel)
            else {
                if (state.question.content !is QuestionContent.FillBlank) Round4AnswerTray(state, editable, onToken, answerLabel)
                Round4WordBank(state, editable, onToken, wordBankLabel)
            }
        }
    }
}

private val BlankMarker = Regex("_{2,}")

@Composable
private fun Round4Header(number: Int, total: Int, onExit: () -> Unit, compact: Boolean, repair: RepairProgress?, savedStars: Int) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        if (!compact) {
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Round4Mascot(25)
                Text(stringResource(R.string.round4_header, number, total), style = OwlaType.h2, color = Round4TealInk)
            }
        }
        val progress = number.toFloat().div(total.coerceAtLeast(1)).coerceIn(0f, 1f)
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            RoundCloseButton(onExit)
            if (repair != null) {
                ProgressPill(repair.repairedCount, repair.total,
                    stringResource(R.string.round_repair_progress, repair.repairedCount, repair.total), repair.stars,
                    Modifier.weight(1f), tone = ProgressPillTone.Secondary)
            } else {
                Box(
                    Modifier.weight(1f).height(10.dp).clip(CircleShape).background(Round4MintBorder)
                        .progressSemantics(progress),
                ) {
                    Box(Modifier.fillMaxWidth(progress).height(10.dp).background(Round4Teal, CircleShape))
                }
            }
        }
        if (repair == null) Text(stringResource(R.string.lesson_best_stars, savedStars), style = OwlaType.caption, color = Round4Ink)
    }
}

@Composable
private fun Round4Prompt(text: String, plain: Boolean = false) {
    val colors = LocalApplicationReviewColors.current
    if (plain) {
        Text(
            text, Modifier.fillMaxWidth().padding(vertical = 4.dp),
            style = OwlaType.h2, color = colors?.ink ?: Round4Ink, textAlign = TextAlign.Center,
        )
        return
    }
    Text(
        text,
        Modifier.fillMaxWidth()
            .background(colors?.let { lerp(it.surface, OwlaColors.SecondaryBase, 0.16f) } ?: Round4PromptColor, RoundedCornerShape(16.dp))
            .border(1.dp, colors?.border ?: Color(0xFFECE2CD), RoundedCornerShape(16.dp))
            .padding(horizontal = 16.dp, vertical = 12.dp),
        style = OwlaType.h2, color = colors?.ink ?: Round4Ink,
    )
}

@Composable
private fun Round4TextInput(
    state: Round4UiState.Question,
    editable: Boolean,
    onText: (String) -> Unit,
    onCheck: () -> Unit,
    label: String? = null,
) {
    val colors = LocalApplicationReviewColors.current
    val focus = LocalFocusManager.current
    val keyboard = LocalSoftwareKeyboardController.current
    val requester = remember { FocusRequester() }
    val bringIntoView = remember { BringIntoViewRequester() }
    var focused by remember { mutableStateOf(false) }
    val imeVisible = WindowInsets.ime.getBottom(LocalDensity.current) > 0
    val inspection = LocalInspectionMode.current
    LaunchedEffect(state.keyboard) {
        if (!inspection && editable) requester.requestFocus()
    }
    LaunchedEffect(focused, imeVisible) {
        if (!inspection && focused && imeVisible) {
            withFrameNanos { }
            bringIntoView.bringIntoView()
        }
    }
    OutlinedTextField(
        value = state.draft,
        onValueChange = onText,
        modifier = Modifier.fillMaxWidth().focusRequester(requester)
            .bringIntoViewRequester(bringIntoView).onFocusChanged { focused = it.isFocused },
        readOnly = !editable,
        label = { Text(label ?: stringResource(R.string.round4_answer)) },
        textStyle = OwlaType.body,
        singleLine = true,
        shape = RoundedCornerShape(14.dp),
        colors = OutlinedTextFieldDefaults.colors(
            focusedBorderColor = colors?.primaryFace ?: Round4Teal, unfocusedBorderColor = colors?.border ?: Round4Teal,
            focusedTextColor = colors?.ink ?: Round4Ink, unfocusedTextColor = colors?.ink ?: Round4Ink,
            focusedLabelColor = colors?.accentInk ?: Round4TealInk, unfocusedLabelColor = colors?.ink ?: Round4Muted,
            focusedContainerColor = colors?.surface ?: Color.White, unfocusedContainerColor = colors?.surface ?: Color.White,
            cursorColor = colors?.accentInk ?: Round4Teal,
        ),
        keyboardOptions = KeyboardOptions(
            capitalization = KeyboardCapitalization.Sentences,
            imeAction = ImeAction.Done,
        ),
        keyboardActions = KeyboardActions(onDone = {
            focus.clearFocus()
            keyboard?.hide()
            onCheck()
        }),
    )
}

@Composable
private fun Round4AnswerTray(state: Round4UiState.Question, editable: Boolean, onToken: (String) -> Unit, labelOverride: String? = null) {
    val colors = LocalApplicationReviewColors.current
    val correct = state.feedback?.isCorrect?.takeIf { it || state.repair == null }
    val label = when {
        state.question.content !is QuestionContent.Translate -> R.string.round4_answer
        colors != null -> R.string.round5_translation
        else -> R.string.round4_translation
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (labelOverride == null) Round4Label(label) else Text(labelOverride, style = OwlaType.caption, color = roundColors().ink)
        FlowRow(
            Modifier.fillMaxWidth().animateContentSize(spring(stiffness = Spring.StiffnessMedium))
                .heightIn(min = 64.dp)
                .background(
                    if (colors != null) round4ReviewTone(colors, correct) else when (correct) {
                        true -> Round4FeedbackGreen
                        false -> Round4FeedbackRed
                        null -> Round4Mint
                    },
                    RoundedCornerShape(16.dp),
                ).border(
                    1.dp, colors?.border ?: if (correct == false) Color(0xFFE8C1B8) else Round4MintBorder, RoundedCornerShape(16.dp),
                ).padding(horizontal = 9.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            val options = state.tokens.associateBy { it.id }
            state.selectedIds.forEach { id ->
                val option = options.getValue(id)
                key(id) {
                    Round4TokenMotion(appear = true, selected = true, enabled = editable) { motion ->
                        WordChip(option.text, { onToken(id) }, motion, selected = true, enabled = editable,
                            correct = correct, colors = round4ChipColors(true, editable, correct))
                    }
                }
            }
        }
    }
}

@Composable
private fun Round4WordBank(state: Round4UiState.Question, editable: Boolean, onToken: (String) -> Unit, labelOverride: String? = null) {
    val fill = state.question.content is QuestionContent.FillBlank
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (labelOverride == null) Round4Label(if (LocalApplicationReviewColors.current != null) R.string.round5_word_bank else R.string.round4_word_bank)
        else Text(labelOverride, style = OwlaType.caption, color = roundColors().ink)
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(7.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            state.tokens.forEach { token ->
                val selected = token.id in state.selectedIds
                val available = editable && (fill || !selected)
                key(token.id) {
                    val correct = state.feedback?.isCorrect?.takeIf { selected && (it || state.repair == null) }
                    Round4TokenMotion(appear = false, selected = selected, enabled = editable) { motion ->
                        WordChip(token.text, { onToken(token.id) }, motion,
                            selected = selected, enabled = available, correct = correct,
                            colors = round4ChipColors(fill && selected, available, correct))
                    }
                }
            }
        }
    }
}

@Composable
private fun round4ChipColors(selected: Boolean, enabled: Boolean, correct: Boolean?): WordChipColors {
    LocalApplicationReviewColors.current?.let { colors ->
        val tone = if (selected || correct != null) round4ReviewTone(colors, correct) else colors.surface
        val ink = when (correct) {
            true -> colors.successInk
            false -> colors.dangerInk
            null -> colors.ink
        }
        return WordChipColors(tone, colors.border, ink)
    }
    val face = when {
        correct == false -> Color(0xFFF4DAD6)
        correct == true -> Color(0xFFD6EFE1)
        selected -> Color(0xFFC7ECE1)
        enabled -> Color.White
        else -> Color(0xFFEEEEE8)
    }
    val edge = when {
        correct == false -> Color(0xFFDBA5A1)
        selected -> Color(0xFF93C9B9)
        else -> Round4ChipBorder
    }
    val ink = when {
        correct == false -> Round4Danger
        correct == true -> Round4Success
        selected -> Round4TealInk
        enabled -> Round4Ink
        else -> Round4Muted
    }
    return WordChipColors(face, edge, ink)
}

private fun round4ReviewTone(colors: RoundColors, correct: Boolean?): Color {
    val tint = when (correct) {
        true -> colors.successInk
        false -> colors.dangerInk
        null -> colors.primaryFace
    }
    return lerp(colors.surface, tint, 0.15f)
}

/** Motion decorates committed selection state and never gates input or answer updates. */
@Composable
private fun Round4TokenMotion(
    appear: Boolean,
    selected: Boolean,
    enabled: Boolean,
    content: @Composable (Modifier) -> Unit,
) {
    val moving = rememberOwlaMotionActive()
    var appeared by rememberSaveable { mutableStateOf(!appear) }
    val progress = remember { Animatable(1f) }
    var previousSelection by remember { mutableStateOf(selected) }
    LaunchedEffect(selected, enabled, moving) {
        val changed = previousSelection != selected
        val entering = !appeared
        appeared = true
        previousSelection = selected
        if (!moving || !enabled) {
            progress.snapTo(1f)
        } else if (entering || changed) {
            progress.snapTo(0f)
            progress.animateTo(1f, spring(dampingRatio = Spring.DampingRatioNoBouncy, stiffness = 800f))
        }
    }
    content(Modifier.graphicsLayer {
        val amount = if (moving) progress.value else 1f
        translationY = (1f - amount) * (if (appear) 12.dp.toPx() else -4.dp.toPx())
        scaleX = 0.94f + 0.06f * amount
        scaleY = scaleX
        alpha = 0.65f + 0.35f * amount
    })
}

@Composable
private fun Round4Label(label: Int) {
    Text(stringResource(label), style = OwlaType.caption, color = LocalApplicationReviewColors.current?.ink ?: Round4Muted)
}

@Composable
private fun Round4Button(label: String, onClick: () -> Unit, enabled: Boolean = true, checking: Boolean = false, danger: Boolean = false) {
    val reviewColors = LocalApplicationReviewColors.current
    if (reviewColors != null && !danger) {
        RoundPrimaryButton(
            label, onClick, enabled = enabled, neutralWhenDisabled = true,
            leadingIcon = if (checking) {
                { CircularProgressIndicator(Modifier.size(16.dp), color = reviewColors.ink, strokeWidth = 2.dp) }
            } else null,
        )
        return
    }
    val color = when {
        danger -> Round4Danger
        enabled -> Round4Teal
        checking -> Color(0xFF8EC7BD)
        else -> Color(0xFFB4C5BC)
    }
    Owla3DButton(
        label, onClick, enabled = enabled,
        baseColor = color, shadowColor = if (enabled) {
            if (danger) Color(0xFF713131) else Round4TealBase
        } else color,
        textColor = if (enabled) Color.White else Round4TealInk,
        height = 48.dp, pressDepth = 4.dp, shape = RoundedCornerShape(16.dp),
        leadingIcon = if (checking) {
            { CircularProgressIndicator(Modifier.size(16.dp), color = Round4TealInk, strokeWidth = 2.dp) }
        } else null,
    )
}

@Composable
private fun Round4Feedback(
    correct: Boolean, ordering: Boolean, correctAnswer: String?, explanation: String?, modifier: Modifier,
    repairing: Boolean,
) {
    val colors = LocalApplicationReviewColors.current
    val ink = when {
        correct -> colors?.successInk ?: Round4Success
        repairing -> colors?.accentInk ?: Round4TealInk
        else -> colors?.dangerInk ?: Round4Danger
    }
    val face = if (colors != null) round4ReviewTone(colors, correct.takeIf { it || !repairing })
        else if (correct) Round4FeedbackGreen else if (repairing) Round4Mint else Round4FeedbackRed
    Row(
        modifier.fillMaxWidth().background(
            face, RoundedCornerShape(18.dp),
        ).padding(14.dp).semantics { liveRegion = LiveRegionMode.Polite },
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Text(
                stringResource(if (correct) R.string.round4_correct else if (repairing) R.string.round_repair_try_again else R.string.round4_wrong),
                style = OwlaType.h2, color = ink,
            )
            Text(
                stringResource(
                    when {
                        correct && ordering -> R.string.round4_correct_order
                        correct -> R.string.round4_correct_answer
                        ordering -> R.string.round4_wrong_order
                        else -> R.string.round4_wrong_answer
                    }
                ),
                style = OwlaType.caption, color = ink,
            )
            if (!correct) {
                correctAnswer?.takeIf { it.isNotBlank() }?.let {
                    Text(stringResource(R.string.feedback_correct_answer, it), style = OwlaType.body, color = colors?.ink ?: Round4Ink)
                }
            }
            explanation?.takeIf { it.isNotBlank() }?.let {
                Text(stringResource(R.string.feedback_explanation), style = OwlaType.caption, color = colors?.ink ?: Round4Ink)
                Text(it, style = OwlaType.body, color = colors?.ink ?: Round4Ink)
            }
        }
        Round4Mascot(50)
    }
}

@Composable
private fun Round4Mascot(size: Int) {
    Image(painterResource(R.drawable.owla_mascot), contentDescription = null, modifier = Modifier.size(size.dp))
}
