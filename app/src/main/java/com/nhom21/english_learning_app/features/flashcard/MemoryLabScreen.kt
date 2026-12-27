package com.nhom21.english_learning_app.features.flashcard

import androidx.annotation.StringRes
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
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
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.rememberOwlaSystemMotionEnabled
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.MemorySimulationLimits
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticeDimens
import com.nhom21.english_learning_app.ui.theme.practiceColors
import kotlin.math.roundToInt
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.delay

internal data class MemoryLabActions(
    val back: () -> Unit,
    val scenario: (MemoryLabScenario) -> Unit,
    val retention: (Int) -> Unit,
    val gap: (Int) -> Unit,
    val add: (FlashcardRating) -> Unit,
    val undo: () -> Unit,
    val restart: () -> Unit,
    val retry: () -> Unit,
)

@Composable
internal fun MemoryLabRoute(onBack: () -> Unit, viewModel: MemoryLabViewModel = hiltViewModel()) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    MemoryLabScreen(
        state,
        MemoryLabActions(
            onBack, viewModel::selectScenario, viewModel::changeRetention, viewModel::chooseGap,
            viewModel::add, viewModel::undo, viewModel::restart, viewModel::retry,
        ),
    )
}

@Composable
internal fun MemoryLabScreen(state: MemoryLabUiState, actions: MemoryLabActions) {
    val colors = practiceColors()
    val active = state.activeResult
    var requestedRow by rememberSaveable { mutableIntStateOf(0) }
    val latestRow = remember { BringIntoViewRequester() }
    val motion = rememberOwlaSystemMotionEnabled()
    val fontScale = LocalDensity.current.fontScale
    val resultCount = active?.input?.reviews?.size
    LaunchedEffect(resultCount, requestedRow) {
        if (resultCount != null && resultCount == requestedRow) {
            if (motion && fontScale <= 1.3f) latestRow.bringIntoView()
            requestedRow = 0
        }
    }
    Column(
        Modifier.fillMaxSize().background(colors.background),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        LabHeader(actions.back)
        BoxWithConstraints(Modifier.weight(1f).widthIn(max = PracticeDimens.maxWidth).fillMaxWidth()) {
            val compact = maxHeight < 520.dp
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 16.dp, top = 8.dp, end = 16.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item("scenarios") {
                    ScenarioPicker(state.scenario) {
                        requestedRow = 0
                        actions.scenario(it)
                    }
                }
                if (compact || fontScale >= 1.7f) {
                    item("curve") { LabCurvePanel(state, actions.retry, 108.dp) }
                } else {
                    stickyHeader("curve") {
                        Box(Modifier.fillMaxWidth().background(colors.background)) {
                            LabCurvePanel(state, actions.retry, 128.dp)
                        }
                    }
                }
                item("retention") { RetentionControl(state.input.targetRetentionPercent, actions.retention) }
                item("reviews") {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        LabReviewControls(
                            state = state,
                            onGap = actions.gap,
                            onAdd = {
                                requestedRow = state.input.reviews.size + 1
                                actions.add(it)
                            },
                            onUndo = {
                                requestedRow = 0
                                actions.undo()
                            },
                            onRestart = {
                                requestedRow = 0
                                actions.restart()
                            },
                        )
                        active?.let { MemoryLabComparison(it, Modifier.bringIntoViewRequester(latestRow)) }
                    }
                }
                item("explain") { LabExplanation() }
            }
        }
    }
}

@Composable
private fun LabHeader(onBack: () -> Unit) {
    val colors = practiceColors()
    Column(Modifier.widthIn(max = PracticeDimens.maxWidth).fillMaxWidth().padding(end = 16.dp, bottom = 4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack, modifier = Modifier.size(48.dp)) {
                Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.flashcard_back), tint = colors.ink)
            }
            Text(
                stringResource(R.string.memory_lab_title),
                Modifier.semantics { heading() },
                style = OwlaType.h2.copy(fontSize = 23.sp, lineHeight = 28.sp),
                color = colors.ink,
            )
        }
        Text(
            stringResource(R.string.memory_lab_disclaimer),
            Modifier.padding(start = 16.dp),
            style = OwlaType.caption,
            color = colors.muted,
        )
    }
}

@Composable
private fun ScenarioPicker(scenario: MemoryLabScenario, onSelect: (MemoryLabScenario) -> Unit) {
    val colors = practiceColors()
    Column {
        Text(stringResource(R.string.memory_lab_scenario), style = OwlaType.caption, color = colors.muted)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(0.dp)) {
            for (option in MemoryLabScenario.entries) {
                FilterChip(
                    selected = option == scenario,
                    onClick = { onSelect(option) },
                    label = { Text(stringResource(option.label), style = OwlaType.caption) },
                    modifier = Modifier.heightIn(min = 48.dp),
                )
            }
        }
    }
}

@get:StringRes
private val MemoryLabScenario.label: Int get() = when (this) {
    MemoryLabScenario.STEADY -> R.string.memory_lab_steady
    MemoryLabScenario.FORGETFUL -> R.string.memory_lab_forgetful
    MemoryLabScenario.ABSENT -> R.string.memory_lab_absent
    MemoryLabScenario.CUSTOM -> R.string.memory_lab_custom
}

@Composable
private fun LabCurvePanel(state: MemoryLabUiState, retry: () -> Unit, plotHeight: Dp) {
    val colors = practiceColors()
    var loading by remember(state.input, state.pending) { mutableStateOf(false) }
    LaunchedEffect(state.input, state.pending) {
        if (state.pending) {
            delay(300.milliseconds)
            loading = true
        }
    }
    LabCard {
        LabTitle(R.string.memory_lab_chart_title)
        val graph = state.result
        if (graph != null) MemoryLabCurve(graph, plotHeight)
        else if (state.error == null) {
            Text(stringResource(R.string.memory_lab_curve_pending), style = OwlaType.caption, color = colors.muted)
        }
        when {
            state.error != null -> {
                val message = if (state.error == ApiErrorType.NETWORK) R.string.memory_lab_connection else R.string.memory_lab_error
                Text(stringResource(message), style = OwlaType.caption, color = colors.ink)
                if (graph != null) Text(stringResource(R.string.memory_lab_stale), style = OwlaType.caption, color = colors.muted)
                OutlinedButton(onClick = retry, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text(stringResource(R.string.flashcard_try_again))
                }
            }
            loading -> Text(
                stringResource(if (graph == null) R.string.memory_lab_waiting else R.string.memory_lab_waiting_previous),
                style = OwlaType.caption, color = colors.muted,
            )
        }
    }
}

@Composable
private fun RetentionControl(value: Int, onValue: (Int) -> Unit) {
    val colors = practiceColors()
    val range = MemorySimulationLimits.TARGET_RETENTION_PERCENT
    val name = stringResource(R.string.memory_lab_target)
    val spoken = stringResource(R.string.memory_percent, value)
    LabCard {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(name, Modifier.weight(1f).semantics { heading() }, style = OwlaType.h2, color = colors.ink)
            Text(spoken, style = OwlaType.h2, color = colors.ink)
        }
        Slider(
            value = value.toFloat(),
            onValueChange = { onValue(it.roundToInt()) },
            valueRange = range.first.toFloat()..range.last.toFloat(),
            steps = range.last - range.first - 1,
            modifier = Modifier.semantics {
                contentDescription = name
                stateDescription = spoken
            },
        )
    }
}

@Composable
private fun LabReviewControls(
    state: MemoryLabUiState,
    onGap: (Int) -> Unit,
    onAdd: (FlashcardRating) -> Unit,
    onUndo: () -> Unit,
    onRestart: () -> Unit,
) {
    val colors = practiceColors()
    val reviews = state.input.reviews
    LabCard {
        LabTitle(R.string.memory_lab_add)
        if (reviews.isEmpty()) {
            Text(stringResource(R.string.memory_lab_first), style = OwlaType.caption, color = colors.muted)
        } else if (state.canAdd) {
            val dayText = if (state.gap == 0) stringResource(R.string.memory_lab_same_day, state.nextDay)
                else pluralStringResource(R.plurals.memory_lab_gap_days, state.gap, state.gap, state.nextDay)
            Text(dayText, style = OwlaType.body, color = colors.ink)
            if (state.maxGap > 0) {
                val less = stringResource(R.string.memory_lab_day_less)
                val more = stringResource(R.string.memory_lab_day_more)
                val gapLabel = stringResource(R.string.memory_lab_gap)
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    IconButton(
                        onClick = { onGap(state.gap - 1) }, enabled = state.gap > 0,
                        modifier = Modifier.size(48.dp).semantics { contentDescription = less },
                    ) { Text(stringResource(R.string.memory_lab_minus), Modifier.clearAndSetSemantics {}, style = OwlaType.h2) }
                    Slider(
                        value = state.gap.toFloat(),
                        onValueChange = { onGap(it.roundToInt()) },
                        valueRange = 0f..state.maxGap.toFloat(),
                        modifier = Modifier.weight(1f).semantics {
                            contentDescription = gapLabel
                            stateDescription = dayText
                        },
                    )
                    IconButton(
                        onClick = { onGap(state.gap + 1) }, enabled = state.gap < state.maxGap,
                        modifier = Modifier.size(48.dp).semantics { contentDescription = more },
                    ) { Text(stringResource(R.string.memory_lab_plus), Modifier.clearAndSetSemantics {}, style = OwlaType.h2) }
                }
            }
        }
        if (!state.canAdd || state.maxGap == 0) Text(
            stringResource(if (!state.canAdd) R.string.memory_lab_count_limit else R.string.memory_lab_day_limit),
            style = OwlaType.caption, color = colors.muted,
        )
        MemoryLabRatingButtons(state.nextDay, state.canAdd, onAdd)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TextButton(onClick = onUndo, enabled = reviews.isNotEmpty(), modifier = Modifier.heightIn(min = 48.dp)) {
                Text(stringResource(R.string.memory_lab_undo))
            }
            TextButton(
                onClick = onRestart,
                enabled = reviews.isNotEmpty() && state.scenario == MemoryLabScenario.CUSTOM,
                modifier = Modifier.heightIn(min = 48.dp),
            ) {
                Text(stringResource(R.string.memory_lab_restart))
            }
        }
    }
}

@Composable
private fun LabExplanation() {
    val colors = practiceColors()
    var open by rememberSaveable { mutableStateOf(false) }
    LabCard {
        val state = stringResource(if (open) R.string.memory_lab_expanded else R.string.memory_lab_collapsed)
        TextButton(
            onClick = { open = !open },
            modifier = Modifier.heightIn(min = 48.dp).semantics { stateDescription = state },
        ) {
            Text(stringResource(R.string.memory_lab_explain), style = OwlaType.h2)
        }
        if (open) {
            Text(
                stringResource(R.string.memory_lab_explain_curve, stringResource(R.string.memory_percent, 100)),
                style = OwlaType.body,
                color = colors.ink,
            )
            for (id in listOf(R.string.memory_lab_explain_stability, R.string.memory_lab_explain_target, R.string.memory_lab_explain_sm2)) {
                Text(stringResource(id), style = OwlaType.body, color = colors.ink)
            }
        }
    }
}

@Composable
internal fun LabTitle(@StringRes title: Int) {
    Text(stringResource(title), Modifier.semantics { heading() }, style = OwlaType.h2, color = practiceColors().ink)
}

@Composable
internal fun LabCard(content: @Composable ColumnScope.() -> Unit) {
    val colors = practiceColors()
    Surface(
        modifier = Modifier.fillMaxWidth(),
        color = colors.surface,
        shape = RoundedCornerShape(20.dp),
        border = BorderStroke(1.dp, colors.border),
    ) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp), content = content)
    }
}
