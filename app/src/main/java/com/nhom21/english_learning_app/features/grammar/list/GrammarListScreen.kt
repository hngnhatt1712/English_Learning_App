package com.nhom21.english_learning_app.features.grammar.list

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.domain.model.Level
import com.nhom21.english_learning_app.features.grammar.components.GrammarLessonCard
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticeDimens
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.practiceColors

@Composable
internal fun GrammarListScreen(
    state: GrammarListUiState,
    onBack: () -> Unit,
    onSelectLevel: (String?) -> Unit,
    onRetry: () -> Unit,
    onRetryLevels: () -> Unit,
    modifier: Modifier = Modifier,
    onLessonSelected: ((String) -> Unit)? = null,
) {
    val colors = practiceColors()
    val quiz = state.mode == GrammarListMode.QUIZ
    val levelsById = remember(state.levels) { state.levels.associateBy { it.id } }
    Box(modifier.fillMaxSize().background(colors.background), contentAlignment = Alignment.TopCenter) {
        Column(Modifier.widthIn(max = PracticeDimens.maxWidth).fillMaxWidth()) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(onBack, Modifier.size(48.dp)) {
                    Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.practice_back), tint = colors.ink)
                }
                Text(
                    stringResource(if (quiz) R.string.practice_grammar_quiz else R.string.practice_grammar),
                    Modifier.weight(1f).padding(end = 8.dp).semantics { heading() },
                    color = colors.ink,
                    style = OwlaType.h1,
                )
            }

            key(state.selectedLevelId) {
                LazyColumn(
                    modifier = Modifier.fillMaxWidth().weight(1f),
                    contentPadding = PaddingValues(start = PracticeDimens.gutter, top = 4.dp,
                        end = PracticeDimens.gutter, bottom = 24.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    item("intro") { GrammarIntro(quiz) }
                    item("filters") {
                        GrammarFilters(state.levels, state.selectedLevelId, onSelectLevel)
                        if (state.levelError) {
                            TextButton(onClick = onRetryLevels, modifier = Modifier.heightIn(min = 48.dp)) {
                                Text(stringResource(R.string.grammar_retry_levels), color = colors.ink)
                            }
                        }
                    }
                    if (state.isRefreshing || state.refreshError != null) {
                        item("refresh") {
                            val error = state.refreshError
                            if (error != null) {
                                GrammarNotice(R.string.grammar_quiz_refresh_error) {
                                    TextButton(onClick = onRetry, modifier = Modifier.heightIn(min = 48.dp)) {
                                        Text(stringResource(R.string.grammar_retry))
                                    }
                                }
                            } else {
                                CircularProgressIndicator(Modifier.size(24.dp), color = PracticePalette.PrimaryFace)
                            }
                        }
                    }
                    when (val content = state.content) {
                        GrammarListContent.Loading -> item("loading") {
                            GrammarNotice(R.string.grammar_loading) {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(28.dp),
                                    color = PracticePalette.PrimaryFace,
                                )
                            }
                        }
                        GrammarListContent.Empty -> item("empty") {
                            GrammarNotice(R.string.grammar_empty) {
                                GrammarMascot(OwlaExpression.Idle, size = 88.dp)
                                if (state.selectedLevelId != null) {
                                    TextButton(onClick = { onSelectLevel(null) }, modifier = Modifier.heightIn(min = 48.dp)) {
                                        Text(stringResource(R.string.grammar_show_all), color = colors.ink)
                                    }
                                }
                            }
                        }
                        is GrammarListContent.Error -> item("error") {
                            GrammarNotice(grammarErrorMessage(content.type)) {
                                Owla3DButton(
                                    text = stringResource(R.string.grammar_retry),
                                    onClick = onRetry,
                                    height = 56.dp,
                                    textColor = OwlaColors.LightTextPrimary,
                                )
                            }
                        }
                        is GrammarListContent.Ready -> items(content.lessons, key = { it.id }) { lesson ->
                            GrammarLessonCard(lesson, levelsById[lesson.levelId], state.mode, onLessonSelected)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun GrammarIntro(quiz: Boolean) {
    val colors = practiceColors()
    val dark = isSystemInDarkTheme()
    val tint = lerp(colors.surface, PracticePalette.PrimaryFace, if (dark) 0.16f else 0.12f)
    Row(
        modifier = Modifier.fillMaxWidth().background(tint, RoundedCornerShape(20.dp)).padding(12.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        GrammarMascot(if (quiz) OwlaExpression.Encourage else OwlaExpression.Teach, size = 64.dp)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                stringResource(if (quiz) R.string.grammar_quiz_intro else R.string.grammar_lesson_intro),
                style = OwlaType.h2,
                color = colors.ink,
            )
            Text(
                stringResource(if (quiz) R.string.grammar_quiz_description else R.string.grammar_lesson_description),
                style = OwlaType.caption.copy(fontSize = 14.sp),
                color = if (dark) colors.ink else colors.muted,
            )
        }
    }
}

@Composable
private fun GrammarMascot(expression: OwlaExpression, size: Dp) {
    val halo = if (isSystemInDarkTheme()) {
        Modifier.background(lerp(OwlaColors.LightSurface, PracticePalette.PrimaryFace, 0.16f), CircleShape)
    } else {
        Modifier
    }
    OwlaMascot(expression, Modifier.size(size).then(halo).padding(4.dp), animationsEnabled = false)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun GrammarFilters(levels: List<Level>, selectedLevelId: String?, onSelectLevel: (String?) -> Unit) {
    FlowRow(
        modifier = Modifier.fillMaxWidth().selectableGroup(),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        GrammarFilterChip(stringResource(R.string.grammar_all_levels), selectedLevelId == null) { onSelectLevel(null) }
        levels.forEach { level ->
            GrammarFilterChip(level.name, level.id == selectedLevelId, level.isGrammarLocked) {
                onSelectLevel(level.id)
            }
        }
    }
}

@Composable
private fun GrammarFilterChip(label: String, selected: Boolean, locked: Boolean = false, onClick: () -> Unit) {
    val colors = practiceColors()
    val lockedLabel = stringResource(R.string.grammar_level_locked_status)
    FilterChip(
        modifier = Modifier.heightIn(min = 48.dp).semantics {
            if (locked) stateDescription = lockedLabel
        },
        selected = selected,
        onClick = onClick,
        enabled = !locked,
        label = { Text(label, style = OwlaType.caption.copy(fontSize = 14.sp)) },
        leadingIcon = when {
            locked -> {
                { Icon(Icons.Rounded.Lock, null, Modifier.size(16.dp), tint = colors.muted) }
            }
            selected -> {
                { Icon(Icons.Rounded.Check, null, Modifier.size(16.dp), tint = PracticePalette.Ink) }
            }
            else -> null
        },
        shape = RoundedCornerShape(24.dp),
        colors = FilterChipDefaults.filterChipColors(
            containerColor = colors.surface,
            labelColor = colors.ink,
            disabledLabelColor = colors.muted,
            selectedContainerColor = PracticePalette.PrimaryFace,
            selectedLabelColor = PracticePalette.Ink,
        ),
    )
}

@Composable
private fun GrammarNotice(@StringRes message: Int, content: @Composable () -> Unit) {
    Column(
        Modifier.fillMaxWidth().padding(vertical = 24.dp).semantics { liveRegion = LiveRegionMode.Polite },
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(stringResource(message), color = practiceColors().ink, style = OwlaType.h2, textAlign = TextAlign.Center)
        content()
    }
}

@StringRes
private fun grammarErrorMessage(type: ApiErrorType): Int = when (type) {
    ApiErrorType.NETWORK -> R.string.grammar_network_error
    ApiErrorType.LEVEL_LOCKED -> R.string.grammar_level_locked
    ApiErrorType.FORBIDDEN -> R.string.grammar_forbidden
    ApiErrorType.NOT_FOUND -> R.string.grammar_level_missing
    ApiErrorType.UNAUTHORIZED -> R.string.grammar_session_expired
    else -> R.string.grammar_server_error
}
