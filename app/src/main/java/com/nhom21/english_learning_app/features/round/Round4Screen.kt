package com.nhom21.english_learning_app.features.round

import androidx.compose.ui.res.pluralStringResource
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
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
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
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
import com.nhom21.english_learning_app.features.review.ResultScreenContent
import com.nhom21.english_learning_app.features.review.toResultUiState
import com.nhom21.english_learning_app.features.review.repairExtraAction
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.answerFeedbackMotion
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaMotionActive
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaSystemMotionEnabled
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.core.ui.components.WordChip
import com.nhom21.english_learning_app.core.ui.components.WordChipColors
import com.nhom21.english_learning_app.core.ui.components.ProgressPillMotionScope
import com.nhom21.english_learning_app.features.round.components.MatchingExitDialog
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.TranslationDirection
import com.nhom21.english_learning_app.features.round.components.Round5Header
import com.nhom21.english_learning_app.features.round.components.RoundCloseButton
import com.nhom21.english_learning_app.features.round.components.RoundExitDialog
import com.nhom21.english_learning_app.features.round.components.RoundLoadingScreen
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.features.round.components.RoundStarProgressBar
import com.nhom21.english_learning_app.features.round.components.round4Palette
import com.nhom21.english_learning_app.ui.theme.LocalRoundColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.RoundColors
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.roundColors

private val LocalApplicationReviewColors = staticCompositionLocalOf<RoundColors?> { null }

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
    // Keeps the saved state of the result page while another page covers it, so it does not celebrate again.
    val resultPage = rememberSaveableStateHolder()
    val repairing = state is Round4UiState.RepairIntro || (state is Round4UiState.Question && state.repair != null)
    BackHandler(enabled = !confirmExit && state != Round4UiState.Exited) {
        if (state is Round4UiState.Completed || state is Round4UiState.Message) onExit()
        else confirmExit = true
    }
    val reviewColors = if (finalReview) roundColors() else null
    val palette = round4Palette
    CompositionLocalProvider(
        LocalApplicationReviewColors provides reviewColors,
        LocalRoundColors provides (reviewColors ?: palette.round),
    ) {
        when (state) {
            Round4UiState.Exited -> Unit
            is Round4UiState.RepairIntro -> MistakeFixScreen(state.total, onStartRepair, onFinishRepair, { confirmExit = true })
            Round4UiState.Loading -> Box(Modifier.fillMaxSize().background(palette.round.background).safeDrawingPadding()) {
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
                Box(Modifier.fillMaxSize().background(palette.round.background).safeDrawingPadding()) {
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
                val result = state.toResultUiState()
                resultPage.SaveableStateProvider(result.id) {
                    ResultScreenContent(
                        result, onContinue = onExit, onRetry = onRetry,
                        extra = repairExtraAction(state.repairedCount, state.repairTotal, onStartRepair),
                    )
                }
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
    val palette = round4Palette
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
        Modifier.fillMaxSize().background(reviewColors?.background ?: palette.page).safeDrawingPadding().imePadding(),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(Modifier.widthIn(max = 520.dp).fillMaxSize().padding(horizontal = 22.dp, vertical = 10.dp)) {
            if (finalReview) {
                val repair = state.repair
                Round5Header(
                    state.number, state.total, state.runStars, onExit,
                    repairCaption = repair?.let { pluralStringResource(R.plurals.round_repair_progress, it.total, it.repairedCount, it.total) },
                    completed = repair?.repairedCount ?: state.answered,
                    progressTotal = repair?.total ?: state.total,
                )
            } else {
                Round4Header(state, onExit, compact = imeVisible)
            }
            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(
                        stringResource(title), Modifier.semantics { heading() },
                        style = if (finalReview) OwlaType.h2 else OwlaType.h1,
                        color = reviewColors?.accentInk ?: palette.round.ink,
                    )
                    if (!finalReview || !state.keyboard || content is QuestionContent.Translate) {
                        Text(stringResource(hint), style = OwlaType.caption, color = reviewColors?.ink ?: palette.muted)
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
                            .background(reviewColors?.let { lerp(it.surface, it.primaryFace, 0.12f) } ?: palette.mint, RoundedCornerShape(18.dp)),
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
                            color = reviewColors?.accentInk ?: palette.round.accentInk, style = OwlaType.caption,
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
                            Text(stringResource(R.string.round3_continue), color = reviewColors?.accentInk ?: palette.round.accentInk)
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
                            color = if (state.repair == null) reviewColors?.dangerInk ?: palette.round.dangerInk else reviewColors?.ink ?: palette.muted,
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
private fun Round4Header(state: Round4UiState.Question, onExit: () -> Unit, compact: Boolean) {
    val palette = round4Palette
    val repair = state.repair
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        if (!compact) {
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.CenterHorizontally),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Round4Mascot(25)
                Text(stringResource(R.string.round4_header, state.number, state.total), style = OwlaType.h2, color = palette.round.accentInk)
            }
        }
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            RoundCloseButton(onExit)
            RoundStarProgressBar(
                completed = repair?.repairedCount ?: state.answered,
                total = repair?.total ?: state.total,
                stars = state.runStars,
                modifier = Modifier.weight(1f),
                caption = repair?.let { pluralStringResource(R.plurals.round_repair_progress, it.total, it.repairedCount, it.total) },
                isRepair = repair != null,
            )
        }
    }
}

@Composable
private fun Round4Prompt(text: String, plain: Boolean = false) {
    val colors = LocalApplicationReviewColors.current
    val palette = round4Palette
    if (plain) {
        Text(
            text, Modifier.fillMaxWidth().padding(vertical = 4.dp),
            style = OwlaType.h2, color = colors?.ink ?: palette.round.ink, textAlign = TextAlign.Center,
        )
        return
    }
    Text(
        text,
        Modifier.fillMaxWidth()
            .background(colors?.let { lerp(it.surface, OwlaColors.SecondaryBase, 0.16f) } ?: palette.prompt, RoundedCornerShape(16.dp))
            .border(1.dp, colors?.border ?: palette.promptBorder, RoundedCornerShape(16.dp))
            .padding(horizontal = 16.dp, vertical = 12.dp),
        style = OwlaType.h2, color = colors?.ink ?: palette.round.ink,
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
    val palette = round4Palette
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
            focusedBorderColor = colors?.primaryFace ?: palette.round.primaryFace, unfocusedBorderColor = colors?.border ?: palette.inputBorder,
            focusedTextColor = colors?.ink ?: palette.round.ink, unfocusedTextColor = colors?.ink ?: palette.round.ink,
            focusedLabelColor = colors?.accentInk ?: palette.round.accentInk, unfocusedLabelColor = colors?.ink ?: palette.muted,
            focusedContainerColor = colors?.surface ?: palette.round.surface, unfocusedContainerColor = colors?.surface ?: palette.round.surface,
            cursorColor = colors?.accentInk ?: palette.round.primaryFace,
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
    val palette = round4Palette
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
                        true -> palette.feedbackCorrect
                        false -> palette.feedbackWrong
                        null -> palette.mint
                    },
                    RoundedCornerShape(16.dp),
                ).border(
                    1.dp, colors?.border ?: if (correct == false) palette.feedbackWrongBorder else palette.round.border, RoundedCornerShape(16.dp),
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
    val palette = round4Palette
    val face = when {
        correct == false -> palette.chipWrong
        correct == true -> palette.chipCorrect
        selected -> palette.chipSelected
        enabled -> palette.round.surface
        else -> palette.chipDisabled
    }
    val edge = when {
        correct == false -> palette.chipWrongBorder
        selected -> palette.chipSelectedBorder
        else -> palette.chipBorder
    }
    val ink = when {
        correct == false -> palette.round.dangerInk
        correct == true -> palette.round.successInk
        selected -> palette.round.accentInk
        enabled -> palette.round.ink
        else -> palette.muted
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
    Text(stringResource(label), style = OwlaType.caption, color = LocalApplicationReviewColors.current?.ink ?: round4Palette.muted)
}

@Composable
private fun Round4Button(label: String, onClick: () -> Unit, enabled: Boolean = true, checking: Boolean = false, danger: Boolean = false) {
    val reviewColors = LocalApplicationReviewColors.current
    val palette = round4Palette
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
        danger -> palette.dangerFace
        enabled -> palette.round.primaryFace
        checking -> palette.buttonChecking
        else -> palette.buttonDisabled
    }
    Owla3DButton(
        label, onClick, enabled = enabled,
        baseColor = color, shadowColor = if (enabled) {
            if (danger) palette.dangerBase else palette.round.primaryBase
        } else color,
        textColor = when {
            danger -> Color.White
            enabled -> palette.round.primaryLabel
            else -> palette.buttonDisabledInk
        },
        height = 48.dp, pressDepth = 4.dp, shape = RoundedCornerShape(16.dp),
        leadingIcon = if (checking) {
            { CircularProgressIndicator(Modifier.size(16.dp), color = palette.buttonDisabledInk, strokeWidth = 2.dp) }
        } else null,
    )
}

@Composable
private fun Round4Feedback(
    correct: Boolean, ordering: Boolean, correctAnswer: String?, explanation: String?, modifier: Modifier,
    repairing: Boolean,
) {
    val colors = LocalApplicationReviewColors.current
    val palette = round4Palette
    val ink = when {
        correct -> colors?.successInk ?: palette.round.successInk
        repairing -> colors?.accentInk ?: palette.round.accentInk
        else -> colors?.dangerInk ?: palette.round.dangerInk
    }
    val face = if (colors != null) round4ReviewTone(colors, correct.takeIf { it || !repairing })
        else if (correct) palette.feedbackCorrect else if (repairing) palette.mint else palette.feedbackWrong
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
                    Text(stringResource(R.string.feedback_correct_answer, it), style = OwlaType.body, color = colors?.ink ?: palette.round.ink)
                }
            }
            explanation?.takeIf { it.isNotBlank() }?.let {
                Text(stringResource(R.string.feedback_explanation), style = OwlaType.caption, color = colors?.ink ?: palette.round.ink)
                Text(it, style = OwlaType.body, color = colors?.ink ?: palette.round.ink)
            }
        }
        Round4Mascot(50)
    }
}

@Composable
private fun Round4Mascot(size: Int) {
    Image(painterResource(R.drawable.owla_mascot), contentDescription = null, modifier = Modifier.size(size.dp))
}
