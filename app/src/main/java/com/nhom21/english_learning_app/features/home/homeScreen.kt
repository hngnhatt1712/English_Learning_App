package com.nhom21.english_learning_app.features.home

import android.content.res.Configuration
import androidx.annotation.DrawableRes
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.navigation.LessonFocusTarget
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.ui.components.showUiError
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaHeaderLogo
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.ProgressPillTone
import com.nhom21.english_learning_app.core.ui.components.StreakBadge
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
fun HomeScreen(
    uiState: HomeUiState,
    modifier: Modifier = Modifier,
    onContinueClick: () -> Unit = {},
    onReviewClick: () -> Unit = {},
    onFlashcardClick: () -> Unit = {},
    onRetry: () -> Unit = {},
) {
    val colors = roundColors()
    Box(
        modifier.fillMaxSize().background(colors.background),
        contentAlignment = Alignment.TopCenter,
    ) {
        when {
            uiState.hasLoadedData -> Column(
                Modifier.widthIn(max = 600.dp).fillMaxSize()
                    .verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                HomeHeader(uiState)
                LearningCard(uiState, onContinueClick)
                BoxWithConstraints(Modifier.fillMaxWidth()) {
                    val sideBySide = maxWidth >= 328.dp && LocalDensity.current.fontScale <= 1.15f
                    if (sideBySide) {
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            FlashcardsCard(uiState.flashcardCount, onFlashcardClick, Modifier.weight(1f))
                            ReviewCard(uiState, onReviewClick, Modifier.weight(1f))
                        }
                    } else {
                        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            FlashcardsCard(uiState.flashcardCount, onFlashcardClick)
                            ReviewCard(uiState, onReviewClick)
                        }
                    }
                }
                LevelProgressCard(uiState.level)
            }
            uiState.refreshError != null -> Box(
                Modifier.widthIn(max = 420.dp).fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
                contentAlignment = Alignment.Center,
            ) {
                ErrorState(uiState.refreshUiError ?: ErrorMapper.map(uiState.refreshError), onRetry = onRetry)
            }
            else -> HomeLoading()
        }
        if (uiState.hasLoadedData && uiState.isLoading) {
            LinearProgressIndicator(
                Modifier.fillMaxWidth().height(2.dp).align(Alignment.TopCenter),
                color = colors.primaryFace,
                trackColor = colors.border,
            )
        }
    }
}

@Composable
private fun HomeHeader(state: HomeUiState) {
    val colors = roundColors()
    Row(
        Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        OwlaHeaderLogo(contentDescription = null, modifier = Modifier.size(44.dp))
        Text(
            text = if (state.username.isBlank()) stringResource(R.string.home_greeting_generic)
                else stringResource(R.string.home_greeting, state.username),
            modifier = Modifier.weight(1f).semantics { heading() },
            style = OwlaType.h1,
            color = colors.ink,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        key(state.ownerGeneration) {
            StreakBadge(streak = state.currentStreak, learnedToday = state.learnedToday)
        }
    }
}

@Composable
private fun LearningCard(state: HomeUiState, onClick: () -> Unit) {
    val colors = roundColors()
    val topicName = state.currentTopicName
    val action = when {
        state.currentRound <= 0 -> R.string.home_view_lesson
        state.isNewTopic == true -> R.string.home_start
        state.isNewTopic == false -> R.string.home_continue
        else -> R.string.home_view_lesson
    }
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(28.dp),
        color = lerp(colors.surface, colors.primaryFace, 0.08f),
        border = BorderStroke(2.dp, colors.border),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    val eyebrow = when (state.isNewTopic) {
                        true -> R.string.home_learning_ready
                        false -> R.string.home_learning_in_progress
                        null -> null
                    }
                    if (topicName != null && eyebrow != null) {
                        Text(stringResource(eyebrow), style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.accentInk)
                    }
                    Text(
                        text = topicName ?: stringResource(R.string.home_learning_title),
                        modifier = Modifier.semantics { heading() },
                        style = OwlaType.h1,
                        color = colors.ink,
                    )
                    val levelName = state.level?.name
                    if (!levelName.isNullOrBlank()) Text(levelName, style = OwlaType.body, color = colors.ink)
                    if (state.currentRound > 0) {
                        Text(stringResource(R.string.home_round_position, state.currentRound, state.totalRounds),
                            style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.accentInk)
                    } else if (topicName == null) {
                        Text(stringResource(R.string.home_learning_empty), style = OwlaType.body, color = colors.ink)
                    }
                }
                OwlaMascot(modifier = Modifier.size(80.dp), animationsEnabled = false)
            }
            if (state.currentRound > 0) {
                LinearProgressIndicator(
                    progress = { state.progressPercent.coerceIn(0f, 1f) },
                    modifier = Modifier.fillMaxWidth().height(8.dp),
                    color = colors.primaryFace,
                    trackColor = colors.border,
                )
            }
            HomePrimaryButton(stringResource(action), onClick)
        }
    }
}

@Composable
private fun FlashcardsCard(count: Int, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val colors = roundColors()
    HomeActionCard(onClick, modifier) {
        TileIcon(R.drawable.ic_flashcard, colors.primaryFace)
        Text(count.toString(), style = OwlaType.h1, color = colors.ink)
        Text(stringResource(R.string.home_flashcards), style = OwlaType.body, color = colors.ink)
    }
}

@Composable
private fun ReviewCard(state: HomeUiState, onClick: () -> Unit, modifier: Modifier = Modifier) {
    val colors = roundColors()
    val reviewTitle = stringResource(R.string.home_review_today)
    if (state.canOpenReview) {
        HomeActionCard(onClick, modifier, accent = true, actionLabel = stringResource(R.string.home_review_now)) {
            TileIcon(R.drawable.ic_clock, OwlaColors.AccentBase)
            Text(reviewTitle, style = OwlaType.h2, color = colors.ink)
            Text(pluralStringResource(R.plurals.home_review_due, state.reviewCount, state.reviewCount),
                style = OwlaType.body, color = colors.ink)
        }
    } else {
        Surface(
            modifier.fillMaxWidth(),
            shape = RoundedCornerShape(28.dp),
            color = colors.surface,
            border = BorderStroke(2.dp, colors.border),
        ) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                OwlaMascot(OwlaExpression.Sleepy, Modifier.size(32.dp), animationsEnabled = false)
                Text(reviewTitle, style = OwlaType.h2, color = colors.ink)
                Text(stringResource(R.string.home_no_review), style = OwlaType.body, color = colors.ink)
            }
        }
    }
}

@Composable
private fun LevelProgressCard(level: HomeLevelProgress?) {
    val colors = roundColors()
    HomeActionCard {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TileIcon(R.drawable.ic_star, OwlaColors.SecondaryBase)
            Text(stringResource(R.string.home_level_progress), style = OwlaType.h2, color = colors.ink,
                modifier = Modifier.weight(1f).semantics { heading() })
        }
        if (level == null) {
            Text(stringResource(R.string.home_level_unavailable), style = OwlaType.body, color = colors.ink)
        } else {
            Text(level.name, style = OwlaType.body, color = colors.ink)
            Text(stringResource(R.string.home_level_stars, level.stars, level.maxStars), style = OwlaType.h1, color = colors.ink)
            ProgressPill(level.stars, level.maxStars, caption = null, stars = null, tone = ProgressPillTone.Secondary)
        }
    }
}

@Composable
private fun HomeActionCard(
    onClick: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
    accent: Boolean = false,
    actionLabel: String? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = roundColors()
    val shape = RoundedCornerShape(28.dp)
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val depth = 4.dp
    val offset by animateDpAsState(if (pressed) depth else 0.dp, tween(if (pressed) 80 else 120), label = "Home card press")
    val face = if (accent) lerp(colors.surface, OwlaColors.AccentBase, 0.10f) else colors.surface
    val clickModifier = if (onClick == null) Modifier else Modifier.clickable(
        interactionSource = interaction, indication = null, role = Role.Button,
        onClickLabel = actionLabel, onClick = onClick,
    )
    Box(modifier.fillMaxWidth().then(clickModifier).padding(bottom = depth)) {
        Box(Modifier.matchParentSize().offset(y = depth).background(colors.border, shape))
        Column(
            Modifier.fillMaxWidth().offset(y = offset).background(face, shape)
                .border(2.dp, colors.border, shape).heightIn(min = 48.dp).padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
            content = content,
        )
        if (onClick != null) {
            Icon(
                Icons.AutoMirrored.Filled.ArrowForward,
                contentDescription = null,
                tint = colors.accentInk,
                modifier = Modifier.align(Alignment.TopEnd).offset(y = offset).padding(12.dp).size(18.dp),
            )
        }
    }
}

@Composable
private fun TileIcon(@DrawableRes icon: Int, tint: Color) {
    Box(
        Modifier.size(32.dp).background(tint.copy(alpha = 0.15f), RoundedCornerShape(12.dp)),
        contentAlignment = Alignment.Center,
    ) {
        Image(painterResource(icon), contentDescription = null, modifier = Modifier.size(22.dp))
    }
}

@Composable
private fun HomeLoading() {
    LoadingSkeleton(Modifier.widthIn(max = 600.dp).fillMaxWidth().padding(16.dp), shimmer = true) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
            SkeletonBlock(48.dp, Modifier.size(48.dp), 24.dp)
            SkeletonBlock(28.dp, Modifier.weight(1f), 12.dp)
            SkeletonBlock(40.dp, Modifier.width(64.dp), 18.dp)
        }
        SkeletonBlock(192.dp, Modifier.fillMaxWidth(), 28.dp)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            SkeletonBlock(112.dp, Modifier.weight(1f), 28.dp)
            SkeletonBlock(112.dp, Modifier.weight(1f), 28.dp)
        }
        SkeletonBlock(124.dp, Modifier.fillMaxWidth(), 28.dp)
    }
}

@Composable
private fun HomePrimaryButton(title: String, onClick: () -> Unit) {
    Owla3DButton(
        text = title, onClick = onClick, height = 56.dp, pressDepth = 6.dp,
        textColor = OwlaColors.LightTextPrimary, labelStyle = OwlaType.button.copy(fontSize = 18.sp),
    )
}

@Composable
fun HomeRoute(
    viewModel: HomeViewModel,
    onNavigateToLesson: (LessonFocusTarget?) -> Unit,
    onNavigateToFlashcards: () -> Unit,
    onNavigateToReview: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val snackbars = remember { SnackbarHostState() }
    val resources = LocalResources.current
    LifecycleResumeEffect(viewModel) {
        viewModel.onResume()
        onPauseOrDispose { viewModel.onPause() }
    }
    LaunchedEffect(state.refreshErrorId, state.refreshError, state.hasLoadedData) {
        val error = state.refreshError
        if (state.hasLoadedData && error != null) {
            val uiError = state.refreshUiError ?: ErrorMapper.map(error)
            snackbars.showUiError(uiError, resources.getString(uiError.message), resources.getString(R.string.home_retry), viewModel::refresh)
        }
    }

    Box(modifier.fillMaxSize()) {
        HomeScreen(
            uiState = state,
            onContinueClick = { onNavigateToLesson(state.lessonTarget) },
            onFlashcardClick = onNavigateToFlashcards,
            onReviewClick = { if (viewModel.uiState.value.canOpenReview) onNavigateToReview() },
            onRetry = viewModel::refresh,
        )
        SnackbarHost(snackbars, Modifier.align(Alignment.BottomCenter).padding(16.dp))
    }
}

@Preview(name = "Home — new learner", showBackground = true, widthDp = 360)
@Composable
fun HomeScreenPreview() {
    HomeScreen(previewState())
}

@Preview(name = "Home — learned today, dark, font 130%", showBackground = true,
    widthDp = 320, fontScale = 1.3f, uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
fun HomeScreenDarkModePreview() {
    HomeScreen(previewState().copy(
        username = "nguyen_hoang_long_username",
        currentStreak = 12,
        learnedToday = true,
        isNewTopic = false,
        currentRound = 3,
        flashcardCount = 24,
        reviewCount = 8,
    ))
}

private fun previewState() = HomeUiState(
    hasLoadedData = true,
    isLoading = false,
    username = "Owla",
    isNewTopic = true,
    currentTopicName = "Self & Family",
    level = HomeLevelProgress("Beginner (A1)", 0, 45),
    currentRound = 1,
    totalRounds = 5,
)
