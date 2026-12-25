package com.nhom21.english_learning_app.features.flashcard

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.horizontalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.EmptyState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.MemoryMeter
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.ui.components.VocabularyAudioState
import com.nhom21.english_learning_app.core.ui.components.showUiError
import com.nhom21.english_learning_app.core.ui.components.spoken
import com.nhom21.english_learning_app.domain.model.FlashcardWord
import com.nhom21.english_learning_app.domain.model.memoryDisplay
import com.nhom21.english_learning_app.features.home.HomeViewModel
import com.nhom21.english_learning_app.features.practice.PracticeHubUiState
import com.nhom21.english_learning_app.features.round.Round1Audio
import com.nhom21.english_learning_app.ui.theme.*

@Composable
internal fun FlashcardLibraryRoute(
    viewModel: FlashcardLibraryViewModel,
    home: HomeViewModel,
    onBack: () -> Unit,
    onReview: () -> Unit,
    onLesson: () -> Unit,
    onWordClick: (FlashcardWord) -> Unit,
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val shared by home.uiState.collectAsStateWithLifecycle()
    LifecycleResumeEffect(viewModel) {
        // Nothing is read again after a visit that rated no word.
        if (viewModel.onResume() || home.uiState.value.refreshError != null) home.refresh() else home.refreshIfDirty()
        onPauseOrDispose {}
    }
    FlashcardLibraryScreen(state, PracticeHubUiState.from(shared).reviewCount.takeIf { shared.refreshError == null }, shared.isLoading,
        onBack, onReview, onLesson, viewModel::search, viewModel::topic,
        viewModel::append, { viewModel.refresh(); home.refresh() }, viewModel::clearFilters, viewModel::loadTopics, onWordClick)
}

@Composable
internal fun FlashcardLibraryScreen(
    state: FlashcardLibraryUiState,
    dueCount: Int?,
    dueLoading: Boolean,
    onBack: () -> Unit,
    onReview: () -> Unit,
    onLesson: () -> Unit,
    onSearch: (String) -> Unit,
    onTopic: (String?) -> Unit,
    onMore: () -> Unit,
    onRetry: () -> Unit,
    onClear: () -> Unit,
    onTopicsRetry: () -> Unit,
    onWordClick: ((FlashcardWord) -> Unit)? = null,
) {
    val colors = practiceColors()
    val audio = rememberFlashcardAudio()
    val focus = LocalFocusManager.current
    val groups = remember(state.words) { state.groups }
    val snackbars = remember { SnackbarHostState() }
    val refreshError = state.refreshError.takeIf { state.total != null }
    val refreshFailed = stringResource(R.string.flashcard_refresh_error)
    val tryAgain = stringResource(R.string.flashcard_try_again)
    val retry by rememberUpdatedState(onRetry)
    LaunchedEffect(refreshError) {
        if (refreshError != null) snackbars.showUiError(ErrorMapper.map(refreshError), refreshFailed, tryAgain) { retry() }
    }
    Column(Modifier.fillMaxSize().background(colors.background).imePadding(), horizontalAlignment = Alignment.CenterHorizontally) {
        LazyColumn(Modifier.weight(1f).widthIn(max = PracticeDimens.maxWidth).fillMaxWidth(),
            contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item("header") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    IconButton(onBack, Modifier.size(48.dp)) {
                        Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.flashcard_back), tint = colors.ink)
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(stringResource(R.string.flashcard_library_title), style = OwlaType.h1, color = colors.ink)
                            Text(stringResource(R.string.flashcard_library_description), style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.muted)
                            val label = when {
                                dueLoading -> stringResource(R.string.flashcard_due_loading)
                                dueCount == null -> stringResource(R.string.flashcard_due_unknown)
                                dueCount == 0 -> stringResource(R.string.flashcard_due_none)
                                else -> pluralStringResource(R.plurals.flashcard_due_words, dueCount, dueCount)
                            }
                            Text(label, style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.ink)
                        }
                        Image(painterResource(R.drawable.ic_flashcard), null, Modifier.size(64.dp))
                    }
                    FlashcardAction(stringResource(R.string.flashcard_review_today), onReview,
                        enabled = dueCount != null && dueCount > 0 && !dueLoading)
                    TextButton(onRetry, enabled = !state.loading && !state.refreshing) {
                        Text(stringResource(if (state.refreshing) R.string.flashcard_refreshing else R.string.flashcard_refresh), color = colors.ink)
                    }
                }
            }
            item("filters") {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(state.query, onSearch, Modifier.fillMaxWidth(),
                        label = { Text(stringResource(R.string.flashcard_search)) }, singleLine = true,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                        keyboardActions = KeyboardActions(onSearch = { focus.clearFocus() }),
                        shape = RoundedCornerShape(20.dp),
                        leadingIcon = { Icon(Icons.Rounded.Search, null) },
                        trailingIcon = { if (state.query.isNotEmpty()) IconButton({ onSearch("") }) {
                            Icon(Icons.Rounded.Close, stringResource(R.string.flashcard_clear_search))
                        } },
                        colors = OutlinedTextFieldDefaults.colors(focusedTextColor = colors.ink,
                            unfocusedTextColor = colors.ink, focusedLabelColor = colors.ink,
                            unfocusedLabelColor = colors.muted, focusedBorderColor = PracticePalette.PrimaryShadow,
                            unfocusedBorderColor = colors.border, cursorColor = colors.ink))
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        @Composable fun chip(id: String?, name: String) {
                            FilterChip(state.topicId == id, { onTopic(id) }, { Text(name) },
                                modifier = Modifier.heightIn(min = 48.dp),
                                shape = RoundedCornerShape(12.dp),
                                border = BorderStroke(2.dp, if (state.topicId == id) PracticePalette.PrimaryShadow else colors.border),
                                colors = FilterChipDefaults.filterChipColors(containerColor = colors.surface,
                                    selectedContainerColor = PracticePalette.PrimaryFace.copy(alpha = 0.18f),
                                    labelColor = colors.ink, selectedLabelColor = colors.ink))
                        }
                        chip(null, stringResource(R.string.flashcard_all_topics))
                        state.topics.forEach { chip(it.id, it.name) }
                    }
                    // The chips already shown stay as they are while the topics are read again.
                    if (state.topicsLoading && state.topics.isEmpty()) Text(stringResource(R.string.flashcard_loading_topics), color = colors.muted)
                    if (state.topicsError && refreshError == null) TextButton(onTopicsRetry) {
                        Text(stringResource(R.string.flashcard_retry_topics), color = colors.ink)
                    }
                }
            }
            item("total") {
                state.total?.let { count -> Text(
                    pluralStringResource(R.plurals.flashcard_words, count, count),
                    style = OwlaType.body.copy(fontWeight = FontWeight.SemiBold), color = colors.ink) }
                if (audio.state == VocabularyAudioState.Error) Text(stringResource(R.string.flashcard_audio_error), color = colors.ink)
            }
            if ((state.loading || state.refreshing) && state.total == null) item("loading") {
                LoadingSkeleton(Modifier.fillMaxWidth(), shimmer = true) {
                    repeat(4) { SkeletonBlock(72.dp, Modifier.fillMaxWidth()) }
                }
            } else if (state.error != null || (state.refreshError != null && state.total == null)) item("error") {
                ErrorState(ErrorMapper.map(state.error ?: state.refreshError ?: ApiErrorType.UNKNOWN), onRetry = onRetry)
            } else if (state.words.isEmpty() && state.total != null) item("empty") {
                if (state.filtered) {
                    EmptyState(
                        title = stringResource(R.string.flashcard_no_results),
                        description = stringResource(R.string.flashcard_no_results_hint),
                        actionLabel = stringResource(R.string.flashcard_clear_filters),
                        onAction = onClear,
                    )
                } else FlashcardEmpty(stringResource(R.string.flashcard_empty_library),
                    stringResource(R.string.flashcard_empty_library_hint), onLesson)
            }
            groups.forEach { (topic, words) ->
                item("topic-$topic") {
                    Text(words.first().topicName, Modifier.semantics { heading() }, style = OwlaType.h2.copy(fontSize = 20.sp), color = colors.ink)
                }
                items(words, key = { "word-${it.id}" }, contentType = { "word" }) { word ->
                    FlashcardWordRow(word, audio, onWordClick)
                }
            }
            item("append") {
                if (state.appending) Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(color = PracticePalette.PrimaryFace)
                    Text(stringResource(R.string.flashcard_loading_more), color = colors.muted)
                } else if (state.hasMore || state.appendError != null) {
                    if (state.appendError != null) Text(stringResource(R.string.flashcard_append_error), color = colors.ink)
                    FlashcardAction(stringResource(if (state.appendError == null) R.string.flashcard_more else R.string.flashcard_try_again), onMore,
                        enabled = !state.refreshing && state.refreshError == null)
                } else if (state.words.isNotEmpty()) Text(stringResource(R.string.flashcard_end), color = colors.muted)
            }
        }
        // Below the list instead of over it, so it never hides the last words.
        SnackbarHost(snackbars)
    }
}

/** One stop for the word and one for the speaker. The word is a button only when [onClick] is set. */
@Composable
private fun FlashcardWordRow(word: FlashcardWord, audio: Round1Audio, onClick: ((FlashcardWord) -> Unit)?) {
    val colors = practiceColors()
    val memory = remember(word) { word.memoryDisplay }
    val description = if (memory == null) stringResource(R.string.flashcard_word_spoken, word.word, word.meaning)
        else stringResource(R.string.flashcard_word_memory_spoken, word.word, word.meaning, memory.spoken())
    val openLabel = stringResource(R.string.memory_open)
    Surface(color = colors.surface, border = BorderStroke(2.dp, colors.border), shape = RoundedCornerShape(20.dp)) {
        Row(Modifier.fillMaxWidth().heightIn(min = 72.dp).padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
            FlashcardAudioButton(word.word, word.audioUrl, audio, spokenLabel = R.string.flashcard_library_play)
            Column(Modifier.weight(1f)
                .then(if (onClick == null) Modifier else Modifier.clickable(onClickLabel = openLabel, role = Role.Button) { onClick(word) })
                .clearAndSetSemantics { contentDescription = description }
                .padding(horizontal = 8.dp)) {
                Text(word.word, style = OwlaType.h2.copy(fontSize = 20.sp), color = colors.ink)
                Text(word.meaning, style = OwlaType.body.copy(fontWeight = FontWeight.Medium), color = colors.muted)
                if (memory != null) MemoryMeter(memory, Modifier.padding(top = 6.dp, bottom = 2.dp))
            }
        }
    }
}
