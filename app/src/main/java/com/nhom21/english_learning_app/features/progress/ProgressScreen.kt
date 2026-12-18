package com.nhom21.english_learning_app.features.progress

import android.text.format.DateFormat
import androidx.annotation.DrawableRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.os.ConfigurationCompat
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.core.ui.components.ProgressPill
import com.nhom21.english_learning_app.core.ui.components.ProgressPillTone
import com.nhom21.english_learning_app.domain.model.ContentStatus
import com.nhom21.english_learning_app.domain.model.LevelProgress
import com.nhom21.english_learning_app.domain.model.Progress
import com.nhom21.english_learning_app.domain.model.QuizKind
import com.nhom21.english_learning_app.domain.model.RecentQuiz
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import java.text.NumberFormat
import java.util.Date
import java.util.Locale
import kotlin.time.ExperimentalTime
import kotlin.time.Instant

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun ProgressScreen(
    state: ProgressUiState,
    selectedLevelId: String?,
    streak: Int?,
    onBack: () -> Unit,
    onTab: (ProgressTab) -> Unit,
    onToggleLevel: (String) -> Unit,
    onRefresh: () -> Unit,
    onReview: () -> Unit,
) {
    val colors = roundColors()
    val overviewScroll = rememberLazyListState()
    val practiceScroll = rememberLazyListState()
    val historyScroll = rememberLazyListState()
    val scroll = when (state.tab) {
        ProgressTab.OVERVIEW -> overviewScroll
        ProgressTab.PRACTICE -> practiceScroll
        ProgressTab.HISTORY -> historyScroll
    }

    Surface(Modifier.fillMaxSize(), color = colors.background, contentColor = colors.ink) {
        Column {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(onClick = onBack, modifier = Modifier.size(48.dp)) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, stringResource(R.string.progress_back))
                }
                Text(
                    stringResource(R.string.progress_title),
                    modifier = Modifier.padding(start = 4.dp).semantics { heading() },
                    style = OwlaType.h1,
                )
            }
            val progress = state.progress
            if (progress == null) {
                Box(Modifier.fillMaxSize().padding(24.dp), contentAlignment = Alignment.Center) {
                    if (state.isLoading) {
                        val loadingLabel = stringResource(R.string.progress_loading)
                        CircularProgressIndicator(Modifier.semantics { stateDescription = loadingLabel }, color = colors.primaryFace)
                    } else {
                        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            OwlaMascot(OwlaExpression.Encourage, Modifier.size(112.dp))
                            Text(
                                stringResource(if (state.error == ApiErrorType.NETWORK) R.string.progress_network else R.string.progress_load_error),
                                style = OwlaType.body,
                                textAlign = TextAlign.Center,
                            )
                            RoundPrimaryButton(stringResource(R.string.progress_retry), onRefresh)
                        }
                    }
                }
            } else {
                ProgressTabs(state.tab, onTab)
                PullToRefreshBox(
                    isRefreshing = state.isLoading,
                    onRefresh = onRefresh,
                    modifier = Modifier.weight(1f),
                ) {
                    LazyColumn(
                        state = scroll,
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 16.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        if (state.error != null) {
                            item("refresh-error") {
                                ProgressCard {
                                    Text(stringResource(R.string.progress_refresh_error), color = colors.dangerInk, style = OwlaType.body)
                                    RoundNeutralButton(stringResource(R.string.progress_retry), onRefresh)
                                }
                            }
                        }
                        when (state.tab) {
                            ProgressTab.OVERVIEW -> {
                                item("total-stars") { TotalStars(progress) }
                                item("streak") { StreakSummary(streak) }
                                if (progress.levels.isNotEmpty()) {
                                    item("levels-title") { SectionTitle(R.string.progress_levels) }
                                    val expanded = state.visibleLevels(selectedLevelId)
                                    items(progress.levels, key = { it.levelId }) { level ->
                                        LevelCard(level, level.levelId in expanded) { onToggleLevel(level.levelId) }
                                    }
                                }
                            }
                            ProgressTab.PRACTICE -> item("practice") { PracticeStatistics(progress, onReview) }
                            ProgressTab.HISTORY -> {
                                item("history-title") { SectionTitle(R.string.progress_history_title) }
                                if (progress.recentQuizzes.isEmpty()) {
                                    item("history-empty") {
                                        ProgressCard {
                                            OwlaMascot(OwlaExpression.Idle, Modifier.align(Alignment.CenterHorizontally).size(96.dp))
                                            Text(
                                                stringResource(R.string.progress_history_empty),
                                                modifier = Modifier.fillMaxWidth(),
                                                style = OwlaType.body,
                                                textAlign = TextAlign.Center,
                                            )
                                        }
                                    }
                                }
                                items(progress.recentQuizzes, key = { it.id }) { RecentQuizCard(it) }
                            }
                        }
                        item("refresh-action") {
                            RoundNeutralButton(stringResource(R.string.progress_refresh), onRefresh, enabled = !state.isLoading)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ProgressTabs(selected: ProgressTab, onTab: (ProgressTab) -> Unit) {
    val colors = roundColors()
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp)
            .clip(RoundedCornerShape(20.dp)).selectableGroup(),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        ProgressTab.entries.forEach { tab ->
            val active = tab == selected
            val label = when (tab) {
                ProgressTab.OVERVIEW -> R.string.progress_overview_tab
                ProgressTab.PRACTICE -> R.string.progress_practice_tab
                ProgressTab.HISTORY -> R.string.progress_history_tab
            }
            Surface(
                Modifier.weight(1f).clip(RoundedCornerShape(16.dp))
                    .selectable(active, role = Role.Tab, onClick = { onTab(tab) }),
                color = if (active) colors.primaryFace else colors.surface,
                contentColor = if (active) colors.primaryLabel else colors.ink,
            ) {
                Box(Modifier.heightIn(min = 48.dp).padding(6.dp), contentAlignment = Alignment.Center) {
                    Text(stringResource(label), style = OwlaType.button, textAlign = TextAlign.Center)
                }
            }
        }
    }
}

@Composable
private fun TotalStars(progress: Progress) {
    val colors = roundColors()
    ProgressCard(color = lerp(colors.surface, OwlaColors.SecondaryBase, 0.12f)) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            MetricIcon(R.drawable.ic_star, tint = OwlaColors.SecondaryBase, size = 44)
            Column(Modifier.weight(1f)) {
                SectionTitle(R.string.progress_total_stars)
                Text(countPair(progress.totalStars, progress.maxStars), style = OwlaType.display)
            }
        }
        ProgressPill(progress.totalStars, progress.maxStars, null, null, tone = ProgressPillTone.Secondary)
    }
}

@Composable
private fun StreakSummary(streak: Int?) {
    ProgressCard {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            MetricIcon(R.drawable.ic_streak)
            Column(Modifier.weight(1f)) {
                SectionTitle(R.string.progress_streak)
                Text(
                    when {
                        streak == null -> stringResource(R.string.progress_streak_unavailable)
                        streak == 0 -> stringResource(R.string.progress_streak_start)
                        else -> pluralStringResource(R.plurals.progress_streak_days, streak, streak)
                    },
                    style = OwlaType.body,
                )
            }
        }
    }
}

@Composable
private fun LevelCard(level: LevelProgress, expanded: Boolean, onToggle: () -> Unit) {
    val colors = roundColors()
    val disclosure = stringResource(if (expanded) R.string.progress_expanded else R.string.progress_collapsed)
    ProgressCard {
        Surface(
            onClick = onToggle,
            shape = RoundedCornerShape(12.dp),
            color = Color.Transparent,
            contentColor = colors.ink,
            modifier = Modifier.fillMaxWidth().semantics { stateDescription = disclosure },
        ) {
            Column(Modifier.heightIn(min = 48.dp).padding(vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(level.name, Modifier.weight(1f), style = OwlaType.h2)
                    Text(countPair(level.stars, level.maxStars), style = OwlaType.button)
                    Icon(
                        if (expanded) Icons.Filled.KeyboardArrowUp else Icons.Filled.KeyboardArrowDown,
                        contentDescription = null,
                    )
                }
                Text(
                    stringResource(statusLabel(level.status)) + " · " + percentLabel(level.progressPercent),
                    style = OwlaType.body,
                )
                ProgressPill(level.stars, level.maxStars, null, null)
            }
        }
        if (expanded) {
            if (level.topics.isEmpty()) {
                Text(stringResource(R.string.progress_no_topics), style = OwlaType.body)
            }
            level.topics.forEach { topic ->
                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = lerp(colors.surface, colors.primaryFace, 0.07f),
                    contentColor = colors.ink,
                ) {
                    Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(topic.name, style = OwlaType.h2)
                        Text(
                            stringResource(R.string.progress_topic_summary, topic.stars, topic.maxStars, stringResource(statusLabel(topic.status))),
                            style = OwlaType.body,
                        )
                        ProgressPill(
                            topic.roundsCompleted, topic.roundsTotal,
                            stringResource(R.string.progress_rounds, topic.roundsCompleted, topic.roundsTotal),
                            null,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun PracticeStatistics(progress: Progress, onReview: () -> Unit) {
    val vocabulary = progress.vocabulary
    val grammar = progress.grammar

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SectionTitle(R.string.progress_vocabulary)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            ProgressCard(Modifier.weight(1f)) {
                MetricIcon(R.drawable.ic_vocabulary_quiz)
                Text(vocabulary.learned.toString(), style = OwlaType.h1)
                Text(stringResource(R.string.progress_words_learned), style = OwlaType.body)
            }
            ProgressCard(Modifier.weight(1f)) {
                MetricIcon(R.drawable.ic_flashcard)
                Text(vocabulary.inFlashcard.toString(), style = OwlaType.h1)
                Text(stringResource(R.string.progress_words_saved), style = OwlaType.body)
            }
        }
        ProgressCard {
            StatRow(stringResource(R.string.progress_due), vocabulary.dueToday.toString())
            if (vocabulary.dueToday > 0) {
                RoundPrimaryButton(stringResource(R.string.progress_review_now), onReview)
            } else {
                Text(stringResource(R.string.progress_nothing_due), style = OwlaType.body)
            }
        }
        ProgressCard {
            StatRow(stringResource(R.string.progress_learning), vocabulary.learning.toString())
            StatRow(stringResource(R.string.progress_reviewing), vocabulary.review.toString())
            StatRow(stringResource(R.string.progress_mastered), vocabulary.mastered.toString())
            StatRow(stringResource(R.string.progress_skipped), vocabulary.skipped.toString())
        }
        SectionTitle(R.string.progress_grammar)
        ProgressCard {
            StatRow(stringResource(R.string.progress_grammar_attempted), countPair(grammar.lessonsAttempted, grammar.lessonsTotal))
            ProgressPill(grammar.lessonsAttempted, grammar.lessonsTotal, null, null)
            StatRow(
                stringResource(R.string.progress_grammar_average),
                grammar.averageBestScorePercent?.let { percentLabel(it) } ?: stringResource(R.string.progress_no_result),
            )
        }
    }
}

@Composable
private fun RecentQuizCard(quiz: RecentQuiz) {
    val type = when (quiz.kind) {
        QuizKind.GRAMMAR_QUIZ -> R.drawable.ic_grammar_quiz to R.string.progress_grammar_quiz
        QuizKind.VOCABULARY_QUIZ -> R.drawable.ic_vocabulary_quiz to R.string.progress_vocabulary_quiz
        QuizKind.UNKNOWN -> R.drawable.ic_grammar to R.string.progress_unknown_quiz
    }
    val time = quizDateLabel(quiz.completedAt)
    ProgressCard {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            MetricIcon(type.first)
            Column(Modifier.weight(1f)) {
                Text(quiz.title, style = OwlaType.h2)
                Text(stringResource(type.second), style = OwlaType.body)
            }
            Text(percentLabel(quiz.scorePercent), style = OwlaType.h1, color = roundColors().accentInk)
        }
        Text(stringResource(R.string.progress_correct, quiz.correctCount, quiz.totalQuestions), style = OwlaType.body)
        Text(time ?: stringResource(R.string.progress_date_unavailable), style = OwlaType.caption.copy(fontSize = 14.sp))
    }
}

@Composable
private fun SectionTitle(id: Int) {
    Text(stringResource(id), style = OwlaType.h2, modifier = Modifier.semantics { heading() })
}

@Composable
private fun StatRow(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(label, Modifier.weight(1.3f), style = OwlaType.body)
        Text(value, Modifier.weight(1f), style = OwlaType.button, textAlign = TextAlign.End)
    }
}

@Composable
private fun ProgressCard(
    modifier: Modifier = Modifier,
    color: Color = roundColors().surface,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = roundColors()
    Surface(
        modifier.fillMaxWidth(),
        shape = RoundedCornerShape(24.dp),
        color = color,
        contentColor = colors.ink,
        border = BorderStroke(2.dp, colors.border),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
    }
}

@Composable
private fun MetricIcon(@DrawableRes id: Int, tint: Color = Color.Unspecified, size: Int = 32) {
    Icon(painterResource(id), contentDescription = null, modifier = Modifier.size(size.dp), tint = tint)
}

private fun statusLabel(status: ContentStatus) = when (status) {
    ContentStatus.COMPLETED -> R.string.progress_status_completed
    ContentStatus.UNLOCKED -> R.string.progress_status_unlocked
    ContentStatus.LOCKED -> R.string.progress_status_locked
    ContentStatus.UNKNOWN -> R.string.progress_status_unknown
}

@Composable
private fun countPair(current: Int, total: Int) = stringResource(R.string.progress_pair, current, total)

@Composable
private fun percentLabel(percent: Double): String {
    val locale = ConfigurationCompat.getLocales(LocalConfiguration.current)[0] ?: Locale.getDefault()
    return remember(percent, locale) {
        NumberFormat.getPercentInstance(locale).apply { maximumFractionDigits = 1 }.format(percent / 100)
    }
}

@OptIn(ExperimentalTime::class)
@Composable
private fun quizDateLabel(timestamp: String): String? {
    val context = LocalContext.current
    val configuration = LocalConfiguration.current
    return remember(timestamp, context, configuration) {
        val instant = try {
            Instant.parse(timestamp)
        } catch (_: IllegalArgumentException) {
            null
        }
        instant?.let {
            val date = Date(it.toEpochMilliseconds())
            context.getString(R.string.progress_date_time, DateFormat.getMediumDateFormat(context).format(date), DateFormat.getTimeFormat(context).format(date))
        }
    }
}
