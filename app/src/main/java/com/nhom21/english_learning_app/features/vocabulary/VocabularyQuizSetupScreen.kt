package com.nhom21.english_learning_app.features.vocabulary

import com.nhom21.english_learning_app.core.ui.retryWaitText
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.EmptyState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.ui.components.rememberRetrySeconds
import com.nhom21.english_learning_app.core.ui.components.*
import com.nhom21.english_learning_app.features.round.components.RoundFrame
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun VocabularyQuizSetupScreen(state: VocabularyQuizUiState, onBack: () -> Unit,
    onTopic: (String) -> Unit, onCount: (Int) -> Unit, onStart: () -> Unit, onRetryTopics: () -> Unit, onLesson: () -> Unit) {
    val colors = roundColors()
    val fewerLabel = stringResource(R.string.quiz_fewer)
    val moreLabel = stringResource(R.string.quiz_more)
    RoundFrame(header = { QuizPageHeader(onBack) }, footer = {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (state.topics.isNotEmpty()) QuizError(state.error, state.invalidContent)
            val waiting = state.error?.let { rememberRetrySeconds(ErrorMapper.map(it)) } ?: 0L
            QuizAction(
                if (waiting > 0L) retryWaitText(waiting) else stringResource(R.string.quiz_start),
                onStart, enabled = state.canStart && waiting == 0L, loading = state.starting,
            )
        }
    }) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Image(painterResource(R.drawable.ic_vocabulary_quiz), null, Modifier.size(72.dp).align(Alignment.CenterHorizontally))
            Text(stringResource(R.string.quiz_intro), Modifier.fillMaxWidth(), style = OwlaType.h1,
                color = colors.accentInk, textAlign = TextAlign.Center)
            Text(stringResource(R.string.quiz_description), Modifier.fillMaxWidth(), style = OwlaType.body,
                color = colors.ink, textAlign = TextAlign.Center)
            Text(stringResource(R.string.quiz_choose_topic), Modifier.semantics { heading() }, style = OwlaType.h2, color = colors.ink)
            when {
                state.loadingTopics && state.topics.isEmpty() -> LoadingSkeleton(Modifier.fillMaxWidth(), shimmer = true) {
                    repeat(3) { SkeletonBlock(72.dp, Modifier.fillMaxWidth()) }
                }
                state.error != null && state.topics.isEmpty() ->
                    ErrorState(ErrorMapper.map(state.error), onRetry = onRetryTopics)
                state.topics.isEmpty() -> EmptyState(
                    title = stringResource(R.string.quiz_empty_title),
                    description = stringResource(R.string.quiz_empty_body),
                    actionLabel = stringResource(R.string.quiz_go_lesson),
                    onAction = onLesson,
                )
                else -> Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    state.topics.forEach { item ->
                        val selected = item.topic.id == state.selectedTopicId
                        AnswerOption(if (selected) AnswerOptionState.Selected else AnswerOptionState.Default,
                            { onTopic(item.topic.id) }, selected = selected, enabled = !state.starting) {
                            Column(Modifier.fillMaxWidth().padding(start = 16.dp, end = 48.dp, top = 12.dp, bottom = 12.dp)) {
                                Text(item.topic.name, style = OwlaType.h2, color = colors.ink)
                                Text(item.levelName, style = OwlaType.caption, color = colors.accentInk)
                            }
                        }
                    }
                }
            }
            Text(stringResource(R.string.quiz_count), Modifier.semantics { heading() }, style = OwlaType.h2, color = colors.ink)
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Owla3DButton("−", { onCount(-1) }, Modifier.width(56.dp).semantics { contentDescription = fewerLabel },
                    height = 48.dp, enabled = !state.starting && state.count > 5, labelStyle = OwlaType.button,
                    baseColor = colors.surface, shadowColor = colors.border, textColor = colors.ink)
                Text(stringResource(R.string.quiz_count_value, state.count), Modifier.weight(1f), style = OwlaType.h2,
                    color = colors.accentInk, textAlign = TextAlign.Center)
                Owla3DButton("+", { onCount(1) }, Modifier.width(56.dp).semantics { contentDescription = moreLabel },
                    height = 48.dp, enabled = !state.starting && state.count < 20, labelStyle = OwlaType.button,
                    baseColor = colors.surface, shadowColor = colors.border, textColor = colors.ink)
            }
        }
    }
}
