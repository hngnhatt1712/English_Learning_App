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
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.VocabularyAudioState
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaSystemMotionEnabled
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.Vocabulary
import com.nhom21.english_learning_app.features.round.Round1Audio
import com.nhom21.english_learning_app.features.round.RoundWordImage
import com.nhom21.english_learning_app.ui.theme.*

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
    FlashcardScreen(state, viewModel::flip, viewModel::rate, viewModel::load,
        onBack = { notify(); onBack() }, onLesson = { notify(); onLesson() })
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
    val currentCard = state.card
    var exitDialog by rememberSaveable { mutableStateOf(false) }
    val requestExit = {
        if (!state.submitting) {
            if (state.card != null && !state.uncertain) exitDialog = true else onBack()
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
    Box(Modifier.fillMaxSize().background(colors.background), contentAlignment = Alignment.TopCenter) {
        Column(Modifier.widthIn(max = 800.dp).fillMaxWidth().verticalScroll(rememberScrollState()).padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconButton(requestExit, enabled = !state.submitting, modifier = Modifier.size(48.dp)) {
                    Icon(Icons.Rounded.Close, stringResource(R.string.flashcard_close), tint = colors.ink)
                }
                if (state.loaded && state.cards.isNotEmpty()) {
                    ProgressPill(state.reviewed, state.cards.size, null, null, Modifier.weight(1f),
                        fillColor = PracticePalette.PrimaryFace)
                    Text("${state.reviewed}/${state.cards.size}", Modifier.padding(start = 8.dp), color = colors.ink)
                }
            }
            Text(stringResource(R.string.flashcard_review_title), style = OwlaType.h1, color = colors.ink)
            when {
                state.loading -> LoadingSkeleton(Modifier.fillMaxWidth(), shimmer = true) {
                    SkeletonBlock(16.dp, Modifier.fillMaxWidth(), 8.dp)
                    SkeletonBlock(256.dp, Modifier.fillMaxWidth(), 28.dp)
                }
                state.complete -> FlashcardEmpty(stringResource(R.string.flashcard_completed),
                    stringResource(R.string.flashcard_completed_hint, state.reviewed), onBack, complete = true)
                state.empty -> FlashcardEmpty(stringResource(R.string.flashcard_empty_review),
                    stringResource(R.string.flashcard_empty_review_hint), onLesson)
                currentCard == null -> ErrorState(
                    ErrorMapper.map(state.error ?: ApiErrorType.UNKNOWN), onRetry = onRetry,
                )
                else -> {
                    val word = currentCard.vocabulary
                    val eventKey = state.cardKey
                    key(eventKey) {
                        FlippableFlashcard(word, state.back, state.submitting || state.uncertain || state.stale,
                            audio, { eventKey?.let(onFlip) }) { revealed ->
                            if (revealed && !state.uncertain && !state.stale) {
                                Text(stringResource(R.string.flashcard_remember), style = OwlaType.body.copy(fontWeight = FontWeight.Medium), color = colors.ink)
                                FlashcardRatingButtons(state.submitting) { rating -> eventKey?.let { onRate(it, rating) } }
                            }
                        }
                    }
                    if (audio.state == VocabularyAudioState.Error) Text(stringResource(R.string.flashcard_audio_error), color = colors.ink)
                    if (state.submitting) {
                        CircularProgressIndicator(color = PracticePalette.PrimaryFace)
                        Text(stringResource(R.string.flashcard_saving), color = colors.ink)
                    }
                    if (state.error != null) {
                        Text(stringResource(if (state.uncertain) R.string.flashcard_rating_uncertain else R.string.flashcard_rating_error), color = colors.ink)
                        if (!state.uncertain && !state.stale) state.selected?.let { rating ->
                            FlashcardAction(stringResource(R.string.practice_retry), { state.cardKey?.let { onRate(it, rating) } }, enabled = !state.submitting)
                        }
                        FlashcardAction(stringResource(R.string.flashcard_return_library), onBack, enabled = !state.submitting)
                    }
                }
            }
        }
    }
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

@Composable
private fun FlashcardRatingButtons(submitting: Boolean, onRate: (FlashcardRating) -> Unit) {
    val ratings = listOf(
        Triple(FlashcardRating.AGAIN, R.string.flashcard_again, OwlaColors.DangerBase to OwlaColors.DangerShadow),
        Triple(FlashcardRating.HARD, R.string.flashcard_hard, PracticePalette.AccentFace to PracticePalette.AccentShadow),
        Triple(FlashcardRating.GOOD, R.string.flashcard_good, PracticePalette.PrimaryFace to PracticePalette.PrimaryShadow),
        Triple(FlashcardRating.EASY, R.string.flashcard_easy, PracticePalette.SuccessFace to PracticePalette.SuccessShadow),
    )
    val labels = ratings.map { stringResource(it.second) }
    val style = OwlaType.button.copy(fontSize = 18.sp)
    val measure = rememberTextMeasurer()
    val density = LocalDensity.current
    val widest = with(density) { labels.maxOf { measure.measure(it, style).size.width }.toDp() + 32.dp }
    val height = with(density) { labels.maxOf { measure.measure(it, style).size.height }.toDp() + 24.dp }.coerceAtLeast(56.dp)
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val columns = if (maxWidth >= widest.coerceAtLeast(96.dp) * 4 + 36.dp) 4 else 2
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            ratings.chunked(columns).forEach { row -> Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                row.forEach { (rating, label, palette) ->
                    Owla3DButton(stringResource(label), { onRate(rating) }, Modifier.weight(1f),
                        baseColor = palette.first, shadowColor = palette.second, textColor = OwlaColors.LightSurface,
                        enabled = !submitting, height = height, labelStyle = style)
                }
            } }
        }
    }
}
