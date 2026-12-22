package com.nhom21.english_learning_app.features.practice

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.features.home.HomeViewModel
import com.nhom21.english_learning_app.features.practice.components.PracticeTile
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.PracticeDimens
import com.nhom21.english_learning_app.ui.theme.practiceColors

@Composable
internal fun PracticeHubRoute(
    viewModel: HomeViewModel,
    onFlashcards: () -> Unit,
    onVocabularyQuiz: () -> Unit,
    onGrammar: () -> Unit,
    onGrammarQuiz: () -> Unit,
) {
    val home by viewModel.uiState.collectAsStateWithLifecycle()
    PracticeHubScreen(
        PracticeHubUiState.from(home), onFlashcards, onVocabularyQuiz, onGrammar, onGrammarQuiz,
        onRetry = viewModel::refresh,
    )
}

@Composable
fun PracticeHubScreen(
    state: PracticeHubUiState,
    onFlashcards: () -> Unit,
    onVocabularyQuiz: () -> Unit,
    onGrammar: () -> Unit,
    onGrammarQuiz: () -> Unit,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val colors = practiceColors()
    Box(modifier.fillMaxSize().background(colors.background), contentAlignment = Alignment.TopCenter) {
        Column(
            Modifier.widthIn(max = PracticeDimens.maxWidth).fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = PracticeDimens.gutter, vertical = PracticeDimens.sectionGap),
            verticalArrangement = Arrangement.spacedBy(PracticeDimens.sectionGap),
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(R.string.practice_title), style = OwlaType.h1, color = colors.ink)
                Text(stringResource(R.string.practice_subtitle),
                    style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.muted)
            }
            Column(verticalArrangement = Arrangement.spacedBy(PracticeDimens.itemGap)) {
                SectionTitle(stringResource(R.string.practice_vocabulary_section))
                PracticeTile(stringResource(R.string.practice_flashcards),
                    stringResource(R.string.practice_flashcards_description), R.drawable.ic_flashcard,
                    onFlashcards, dueCount = state.reviewCount,
                    statusLabel = if (state.isStale) stringResource(R.string.practice_last_known) else null)
                PracticeTile(stringResource(R.string.practice_vocabulary_quiz),
                    stringResource(R.string.practice_vocabulary_quiz_description),
                    R.drawable.ic_vocabulary_quiz, onVocabularyQuiz)
            }
            Column(verticalArrangement = Arrangement.spacedBy(PracticeDimens.itemGap)) {
                SectionTitle(stringResource(R.string.practice_grammar_section))
                PracticeTile(stringResource(R.string.practice_grammar),
                    stringResource(R.string.practice_grammar_description), R.drawable.ic_grammar, onGrammar)
                PracticeTile(stringResource(R.string.practice_grammar_quiz),
                    stringResource(R.string.practice_grammar_quiz_description), R.drawable.ic_grammar_quiz, onGrammarQuiz)
            }
            if (state.isLoading && state.reviewCount == null) {
                LoadingSkeleton(Modifier.fillMaxWidth()) {
                    SkeletonBlock(24.dp, Modifier.fillMaxWidth(0.42f), 12.dp)
                }
            } else if (state.error != null) {
                ErrorState(state.uiError ?: ErrorMapper.map(state.error), onRetry = onRetry, inline = true)
            } else if (state.isLoading) {
                LinearProgressIndicator(Modifier.fillMaxWidth(), color = colors.ink, trackColor = colors.border)
            }
        }
    }
}

@Composable
private fun SectionTitle(title: String) {
    Text(title, style = OwlaType.caption.copy(fontSize = 14.sp), color = practiceColors().muted)
}
