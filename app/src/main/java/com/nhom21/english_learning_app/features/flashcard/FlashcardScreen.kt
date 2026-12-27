package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.core.feedback.FeedbackEvent
import com.nhom21.english_learning_app.core.feedback.rememberFeedback

import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.VocabularyAudioState
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaSystemMotionEnabled
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.Vocabulary
import com.nhom21.english_learning_app.features.round.Round1Audio
import com.nhom21.english_learning_app.features.round.RoundWordImage
import com.nhom21.english_learning_app.ui.theme.*
import kotlinx.coroutines.delay

private const val CheckingNoticeDelayMillis = 300L

@Composable
internal fun FlashcardReviewRoute(
    viewModel: FlashcardViewModel,
    onBack: () -> Unit,
    onLesson: () -> Unit,
    onChanged: (String, Boolean) -> Unit,
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val changes by viewModel.changes.collectAsStateWithLifecycle()
    val notify = {
        viewModel.consumeChange()?.let { (owner, confirmed) -> onChanged(owner, confirmed) }
    }
    LaunchedEffect(changes, state.ownerGeneration) { notify() }
    FlashcardScreen(state, viewModel::flip, viewModel::rate, viewModel::retry,
        onBack = { viewModel.leave(); notify(); onBack() }, onLesson = { notify(); onLesson() })
}

@Composable
internal fun FlashcardScreen(
    state: FlashcardUiState,
    onFlip: (ReviewCardKey) -> Unit,
    onRate: (ReviewCardKey, FlashcardRating) -> Unit,
    onRetry: () -> Unit,
    onBack: () -> Unit,
    onLesson: () -> Unit,
) {
    val colors = practiceColors()
    val phase = state.phase
    val submitting = phase is ReviewPhase.Submitting
    var exitDialog by rememberSaveable { mutableStateOf(false) }
    val requestExit = {
        if (!submitting) {
            if (phase is ReviewPhase.Reviewing) exitDialog = true else onBack()
        }
    }
    BackHandler { requestExit() }
    val audio = rememberFlashcardAudio()
    LaunchedEffect(state.cardKey) { audio.stop() }
    if (exitDialog) AlertDialog(
        onDismissRequest = { exitDialog = false },
        title = { Text(stringResource(R.string.flashcard_exit_title), color = colors.ink) },
        text = { Text(stringResource(R.string.flashcard_exit_description), color = colors.ink) },
        confirmButton = { TextButton({ exitDialog = false; onBack() }) { Text(stringResource(R.string.flashcard_leave), color = colors.ink) } },
        dismissButton = { TextButton({ exitDialog = false }) { Text(stringResource(R.string.flashcard_stay), color = colors.ink) } },
        containerColor = colors.surface,
    )
    Box(Modifier.fillMaxSize().background(colors.background).safeDrawingPadding(),
        contentAlignment = Alignment.TopCenter) {
        Column(Modifier.widthIn(max = 800.dp).fillMaxSize().padding(horizontal = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(requestExit, enabled = !submitting, modifier = Modifier.size(48.dp)) {
                    Icon(Icons.Rounded.Close, stringResource(R.string.flashcard_close), tint = colors.ink)
                }
                val progress = state.progress
                if (progress.total > 0) {
                    ProgressPill(progress.done, progress.total, null, Modifier.weight(1f),
                        fillColor = PracticePalette.PrimaryFace)
                    Text("${progress.done}/${progress.total}", Modifier.padding(start = 8.dp), color = colors.ink)
                }
            }
            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(vertical = 16.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Text(stringResource(R.string.flashcard_review_title), style = OwlaType.h1, color = colors.ink)
                when (phase) {
                    ReviewPhase.Loading -> LoadingSkeleton(Modifier.fillMaxWidth(), shimmer = true) {
                        SkeletonBlock(16.dp, Modifier.fillMaxWidth(), 8.dp)
                        SkeletonBlock(256.dp, Modifier.fillMaxWidth(), 28.dp)
                    }
                    is ReviewPhase.LoadFailed -> ErrorState(ErrorMapper.map(phase.error), onRetry = onRetry)
                    ReviewPhase.Empty -> FlashcardEmpty(stringResource(R.string.flashcard_empty_review),
                        stringResource(R.string.flashcard_empty_review_hint), onLesson)
                    ReviewPhase.Complete -> FlashcardEmpty(stringResource(R.string.flashcard_completed),
                        completedText(state.progress.done), onBack, complete = true)
                    is ReviewPhase.CheckFailed -> CheckFailed(phase, state.progress, onRetry, onBack)
                    is ReviewPhase.Reviewing, is ReviewPhase.Submitting,
                    is ReviewPhase.Verifying, is ReviewPhase.Unconfirmed, is ReviewPhase.Checking -> {
                        phase.pass?.let { pass ->
                            ReviewCard(phase, pass, state.cardKey, audio, onFlip, onRate)
                        }
                        ReviewStatus(phase, state.cardKey, onRate, onRetry, onBack)
                    }
                }
            }
        }
        // Last, so it is on top: accessibility services never see a node covered by the scrolling content.
        ReviewAnnouncer(state, Modifier.align(Alignment.TopStart))
    }
}

@Composable
private fun ReviewCard(
    phase: ReviewPhase,
    pass: ReviewPass,
    cardKey: ReviewCardKey?,
    audio: Round1Audio,
    onFlip: (ReviewCardKey) -> Unit,
    onRate: (ReviewCardKey, FlashcardRating) -> Unit,
) {
    val colors = practiceColors()
    val reviewing = phase as? ReviewPhase.Reviewing
    // Every other phase with a card follows a rating, so the answer side is showing.
    val back = reviewing?.back ?: true
    if (pass.kind == ReviewPassKind.Forgotten && pass.position == 0) {
        Text(stringResource(R.string.flashcard_review_forgotten), color = colors.ink,
            style = OwlaType.body.copy(fontWeight = FontWeight.Medium), textAlign = TextAlign.Center)
    }
    if (reviewing?.previousRemoved == true) {
        Text(stringResource(R.string.flashcard_previous_removed), color = colors.muted, style = OwlaType.body,
            textAlign = TextAlign.Center)
    }
    key(cardKey) {
        FlippableFlashcard(pass.card.vocabulary, back, locked = reviewing == null,
            audio, { cardKey?.let(onFlip) }) { revealed ->
            if (revealed && phase !is ReviewPhase.Unconfirmed) {
                Text(stringResource(R.string.flashcard_remember), style = OwlaType.body.copy(fontWeight = FontWeight.Medium), color = colors.ink,
                    textAlign = TextAlign.Center)
                if (reviewing?.notSaved == true) StatusText(stringResource(R.string.flashcard_rating_not_saved))
                if (phase is ReviewPhase.Verifying) DelayedContent(CheckingNoticeDelayMillis) {
                    StatusText(stringResource(R.string.flashcard_verifying_rating))
                }
                FlashcardRatingButtons(pass.card.intervalPreview, enabled = reviewing != null) { rating ->
                    cardKey?.let { onRate(it, rating) }
                }
            }
        }
    }
    if (audio.state == VocabularyAudioState.Error) Text(stringResource(R.string.flashcard_audio_error),
        color = colors.ink, textAlign = TextAlign.Center)
}

/** What is happening to the last rating, shown under the card. */
@Composable
private fun ReviewStatus(
    phase: ReviewPhase,
    cardKey: ReviewCardKey?,
    onRate: (ReviewCardKey, FlashcardRating) -> Unit,
    onRetry: () -> Unit,
    onBack: () -> Unit,
) {
    when (phase) {
        is ReviewPhase.Submitting -> BusyNotice(stringResource(R.string.flashcard_saving))
        // A retry has no card to look at, so it answers the tap at once.
        is ReviewPhase.Checking -> DelayedContent(if (phase.pass == null) 0 else CheckingNoticeDelayMillis) {
            BusyNotice(stringResource(R.string.flashcard_checking))
        }
        is ReviewPhase.Unconfirmed -> {
            StatusText(stringResource(R.string.flashcard_rating_uncertain))
            FlashcardAction(stringResource(R.string.flashcard_check_again), onRetry)
            OutlinedButton(
                onClick = onBack,
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = practiceColors().ink),
            ) {
                Text(stringResource(R.string.flashcard_return_library))
            }
        }
        is ReviewPhase.Reviewing -> phase.rejected?.let { rejected ->
            StatusText(stringResource(R.string.flashcard_rating_error))
            FlashcardAction(stringResource(R.string.flashcard_try_again), { cardKey?.let { onRate(it, rejected.rating) } })
            FlashcardAction(stringResource(R.string.flashcard_return_library), onBack)
        }
        else -> Unit
    }
}

@Composable
private fun CheckFailed(phase: ReviewPhase.CheckFailed, progress: ReviewProgress, onRetry: () -> Unit, onBack: () -> Unit) {
    if (progress.ratings > 0) {
        StatusText(stringResource(R.string.flashcard_ratings_saved))
    }
    ErrorState(ErrorMapper.map(phase.error), onRetry = onRetry,
        secondaryLabel = stringResource(R.string.flashcard_return_library), onSecondary = onBack)
}

@Composable
private fun StatusText(text: String) = Text(text,
    Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = practiceColors().ink,
    style = OwlaType.body.copy(fontWeight = FontWeight.Medium), textAlign = TextAlign.Center)

@Composable
private fun BusyNotice(text: String) {
    CircularProgressIndicator(color = PracticePalette.PrimaryFace)
    Text(text, color = practiceColors().ink, textAlign = TextAlign.Center)
}

/** Fast answers finish before the notice would appear, so it never flashes. */
@Composable
private fun DelayedContent(delayMillis: Long, content: @Composable () -> Unit) {
    var visible by remember { mutableStateOf(delayMillis == 0L) }
    LaunchedEffect(Unit) {
        delay(delayMillis)
        visible = true
    }
    if (visible) content()
}

@Composable
private fun completedText(words: Int): String =
    if (words == 0) stringResource(R.string.flashcard_completed_none)
    else pluralStringResource(R.plurals.flashcard_completed_words, words, words)

/**
 * One permanent live region. TalkBack announces it when its text changes, which happens once per new
 * pass and once on completion; it is cleared while waiting so that two passes in a row both speak.
 */
@Composable
private fun ReviewAnnouncer(state: FlashcardUiState, modifier: Modifier) {
    val phase = state.phase
    val message = when {
        phase == ReviewPhase.Complete ->
            stringResource(R.string.flashcard_completed) + " " + completedText(state.progress.done)
        phase is ReviewPhase.Reviewing && phase.pass.position == 0 && phase.rejected == null -> when (phase.pass.kind) {
            ReviewPassKind.First -> ""
            ReviewPassKind.Forgotten -> stringResource(R.string.flashcard_review_forgotten)
            ReviewPassKind.Mixed -> stringResource(R.string.flashcard_review_more)
        }
        else -> ""
    }
    Box(modifier.size(1.dp).semantics {
        liveRegion = LiveRegionMode.Polite
        // Left out while empty, so TalkBack has nothing to stop on.
        if (message.isNotEmpty()) contentDescription = message
    })
}

@Composable
private fun FlippableFlashcard(
    word: Vocabulary, back: Boolean, locked: Boolean, audio: Round1Audio, onFlip: () -> Unit,
    ratingContent: @Composable (Boolean) -> Unit,
) {
    val colors = practiceColors()
    val motion = rememberOwlaSystemMotionEnabled()
    val angle by animateFloatAsState(if (back) 180f else 0f, tween(if (motion) 350 else 0), label = "Flashcard flip")
    val showBack = if (motion) angle >= 90f else back
    val settled = !motion || angle == 0f || angle == 180f
    val shape = RoundedCornerShape(28.dp)
    val flipLabel = stringResource(R.string.flashcard_flip)
    val feedback = rememberFeedback()
    val flip = { if (!locked && settled) { feedback(FeedbackEvent.Flip); onFlip() } }
    Box(Modifier.fillMaxWidth().padding(bottom = 6.dp)) {
        Box(Modifier.matchParentSize().offset(y = 6.dp).background(colors.base, shape))
        Column(
            Modifier.fillMaxWidth().graphicsLayer {
                rotationY = if (motion) angle else 0f
                cameraDistance = 12 * density
            }.background(colors.surface, shape).border(2.dp, colors.border, shape)
                .clickable(enabled = !locked && settled, role = Role.Button, onClickLabel = flipLabel, onClick = flip)
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            // The back's local counter-rotation keeps its text upright. Only one face is composed.
            Column(Modifier.fillMaxWidth().heightIn(min = 200.dp).graphicsLayer {
                rotationY = if (motion && showBack) 180f else 0f
            }, horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically)) {
                if (!showBack) {
                    Text(word.word, style = OwlaType.display, color = colors.ink, textAlign = TextAlign.Center)
                    FlashcardAudioButton(word.word, word.audioUrl, audio)
                    Text(stringResource(R.string.flashcard_front_hint), color = colors.muted)
                } else {
                    Text(word.meaning, style = OwlaType.h1, color = colors.ink, textAlign = TextAlign.Center)
                    Text(word.phonetic, style = OwlaType.body.copy(fontFamily = androidx.compose.ui.text.font.FontFamily.SansSerif), color = colors.muted)
                    word.example?.takeIf { it.isNotBlank() }?.let {
                        Text(it, style = OwlaType.body.copy(fontWeight = FontWeight.Medium), color = colors.ink, textAlign = TextAlign.Center)
                    }
                    word.imageUrl?.let { RoundWordImage(it, Modifier.fillMaxWidth().height(144.dp), stringResource(R.string.flashcard_image_unavailable)) }
                    Text(stringResource(R.string.flashcard_back_hint), color = colors.muted)
                }
            }
        }
    }
    if (!back && settled) FlashcardAction(stringResource(R.string.flashcard_show_answer), flip, enabled = !locked)
    ratingContent(back && showBack && settled)
}
