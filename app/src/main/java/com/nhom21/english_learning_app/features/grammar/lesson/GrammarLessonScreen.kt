package com.nhom21.english_learning_app.features.grammar.lesson

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.domain.model.GrammarLessonDetail
import com.nhom21.english_learning_app.features.grammar.components.GrammarMarkdown
import com.nhom21.english_learning_app.features.grammar.components.GrammarStepper
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticeDimens
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.practiceColors

@Composable
internal fun GrammarLessonScreen(
    state: GrammarLessonUiState,
    onBack: () -> Unit,
    onNextStep: (GrammarLessonStep) -> Unit,
    onRetry: () -> Unit,
    onStartPractice: ((String) -> Unit)?,
    modifier: Modifier = Modifier,
    levelName: String? = null,
) {
    val colors = practiceColors()
    val content = state.content
    val ready = content as? GrammarLessonContent.Ready
    Box(
        modifier.fillMaxSize().background(colors.background).safeDrawingPadding(),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(Modifier.widthIn(max = PracticeDimens.maxWidth).fillMaxSize()) {
            Row(
                Modifier.fillMaxWidth().padding(start = 8.dp, end = 16.dp, top = 4.dp, bottom = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(onBack, Modifier.size(48.dp)) {
                    Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.practice_back), tint = colors.ink)
                }
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(
                        ready?.lesson?.title ?: stringResource(R.string.practice_grammar),
                        Modifier.semantics { heading() },
                        color = colors.ink,
                        style = OwlaType.h1,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                    if (!levelName.isNullOrBlank()) {
                        Surface(color = colors.surface, shape = CircleShape, border = BorderStroke(2.dp, colors.border)) {
                            Text(
                                levelName, Modifier.padding(horizontal = 8.dp, vertical = 2.dp),
                                color = colors.ink, style = OwlaType.caption.copy(fontSize = 14.sp),
                                maxLines = 1, overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                }
            }

            when (content) {
                GrammarLessonContent.Loading -> LoadingSkeleton(
                    Modifier.fillMaxWidth().weight(1f).padding(PracticeDimens.gutter), shimmer = true,
                ) {
                    SkeletonBlock(48.dp, Modifier.fillMaxWidth())
                    SkeletonBlock(220.dp, Modifier.fillMaxWidth(), 24.dp)
                    SkeletonBlock(64.dp, Modifier.fillMaxWidth())
                }
                is GrammarLessonContent.Error -> ErrorState(
                    ErrorMapper.map(content.type),
                    Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(PracticeDimens.gutter),
                    onRetry = onRetry,
                )
                is GrammarLessonContent.Ready -> {
                    val practiceAvailable = content.canStartPractice(onStartPractice != null)
                    GrammarStepper(
                        content.step,
                        Modifier.padding(horizontal = PracticeDimens.gutter, vertical = 8.dp),
                    )
                    key(state.lessonId, content.step) {
                        Column(
                            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())
                                .padding(horizontal = PracticeDimens.gutter, vertical = 16.dp),
                            verticalArrangement = Arrangement.spacedBy(16.dp),
                        ) {
                            when (content.step) {
                                GrammarLessonStep.EXPLANATION -> GrammarExplanationContent(content.lesson.explanation)
                                GrammarLessonStep.EXAMPLE -> GrammarExampleContent(content.lesson.example)
                                GrammarLessonStep.PRACTICE -> GrammarPracticeIntro(content.lesson, practiceAvailable)
                            }
                        }
                    }
                    Surface(color = colors.background) {
                        Box(Modifier.fillMaxWidth().padding(horizontal = PracticeDimens.gutter, vertical = 8.dp)) {
                            when (content.step) {
                                GrammarLessonStep.EXPLANATION -> LessonButton(
                                    stringResource(R.string.grammar_detail_continue),
                                    { onNextStep(content.step) },
                                )
                                GrammarLessonStep.EXAMPLE -> LessonButton(
                                    stringResource(R.string.grammar_detail_practice),
                                    { onNextStep(content.step) },
                                )
                                GrammarLessonStep.PRACTICE -> LessonButton(
                                    stringResource(
                                        if (content.lesson.practiceQuestionCount <= 0) R.string.grammar_detail_no_practice
                                        else if (practiceAvailable) R.string.grammar_detail_start_practice
                                        else R.string.grammar_coming_soon,
                                    ),
                                    { if (practiceAvailable) onStartPractice?.invoke(state.lessonId) },
                                    enabled = practiceAvailable,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun GrammarExplanationContent(markdown: String) {
    val colors = practiceColors()
    Row(
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        LessonMascot(OwlaExpression.Teach, 64.dp)
        Surface(
            modifier = Modifier.weight(1f),
            shape = RoundedCornerShape(16.dp),
            color = lerp(colors.surface, PracticePalette.PrimaryFace, 0.12f),
        ) {
            Text(
                stringResource(R.string.grammar_detail_explanation_intro),
                Modifier.padding(12.dp),
                color = colors.ink,
                style = OwlaType.body,
            )
        }
    }
    LessonCard { GrammarMarkdown(markdown, highlightEmphasis = false) }
}

@Composable
private fun GrammarExampleContent(markdown: String) {
    val colors = practiceColors()
    Text(
        stringResource(R.string.grammar_detail_examples), Modifier.semantics { heading() },
        color = colors.ink, style = OwlaType.h2,
    )
    LessonCard { GrammarMarkdown(markdown, highlightEmphasis = true) }
}

@Composable
private fun GrammarPracticeIntro(lesson: GrammarLessonDetail, practiceAvailable: Boolean) {
    val colors = practiceColors()
    LessonCard {
        Column(
            Modifier.fillMaxWidth(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            LessonMascot(OwlaExpression.Idle, 112.dp)
            Text(
                stringResource(R.string.grammar_detail_practice_intro), Modifier.semantics { heading() },
                color = colors.ink, style = OwlaType.h2, textAlign = TextAlign.Center,
            )
            Text(lesson.title, color = colors.ink, style = OwlaType.body, textAlign = TextAlign.Center)
            if (lesson.practiceQuestionCount > 0) {
                Text(
                    pluralStringResource(
                        R.plurals.grammar_detail_practice_count, lesson.practiceQuestionCount,
                        lesson.practiceQuestionCount,
                    ),
                    color = colors.ink, style = OwlaType.body, textAlign = TextAlign.Center,
                )
                Text(
                    stringResource(
                        if (practiceAvailable) R.string.grammar_detail_practice_prompt
                        else R.string.grammar_detail_practice_unavailable,
                    ),
                    color = colors.muted, style = OwlaType.body, textAlign = TextAlign.Center,
                )
            } else {
                Text(
                    stringResource(R.string.grammar_detail_practice_empty),
                    color = colors.muted, style = OwlaType.body, textAlign = TextAlign.Center,
                )
            }
        }
    }
}

@Composable
private fun LessonCard(content: @Composable () -> Unit) {
    val colors = practiceColors()
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(20.dp),
        color = colors.surface,
        border = BorderStroke(2.dp, colors.border),
    ) {
        Box(Modifier.padding(16.dp)) { content() }
    }
}



@Composable
private fun LessonMascot(expression: OwlaExpression, size: Dp) {
    val halo = if (isOwlaDarkTheme()) {
        Modifier.background(lerp(OwlaColors.LightSurface, PracticePalette.PrimaryFace, 0.16f), CircleShape)
    } else Modifier
    OwlaMascot(expression, Modifier.size(size).then(halo))
}

@Composable
private fun LessonButton(text: String, onClick: () -> Unit, enabled: Boolean = true) {
    val colors = practiceColors()
    Owla3DButton(
        text = text,
        onClick = onClick,
        enabled = enabled,
        height = 56.dp,
        baseColor = if (enabled) PracticePalette.PrimaryFace else colors.lockedFace,
        shadowColor = if (enabled) PracticePalette.PrimaryShadow else colors.lockedBase,
        textColor = if (enabled) PracticePalette.Ink else colors.muted,
        labelStyle = OwlaType.h2.copy(fontSize = 18.sp, fontWeight = FontWeight.Bold),
    )
}
