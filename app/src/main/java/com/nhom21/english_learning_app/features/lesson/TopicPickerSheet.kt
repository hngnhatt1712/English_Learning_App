package com.nhom21.english_learning_app.features.lesson

import androidx.compose.foundation.clickable
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun TopicPickerSheet(
    state: LessonUiState,
    onTopicSelected: (String) -> Unit,
    onLevelSelected: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val colors = roundColors()
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = colors.surface) {
        Column(
            Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                stringResource(R.string.lesson_choose_topic), Modifier.semantics { heading() },
                style = OwlaType.h1, color = colors.ink,
            )
            state.topics.forEach { topic ->
                val completed = topic.isCompleted && !topic.isLocked
                PickerRow(
                    label = topic.name,
                    status = when {
                        topic.isLocked -> R.string.lesson_topic_locked_label
                        completed -> R.string.lesson_topic_completed
                        else -> R.string.lesson_topic_available
                    },
                    locked = topic.isLocked,
                    marked = completed,
                    enabled = !state.isLevelSwitching,
                    onClick = {
                        onDismiss()
                        onTopicSelected(topic.topicId)
                    },
                )
            }

            if (state.levels.isNotEmpty()) {
                Text(
                    stringResource(R.string.lesson_choose_level), Modifier.padding(top = 12.dp).semantics { heading() },
                    style = OwlaType.h2, color = colors.ink,
                )
                state.levels.forEach { level ->
                    val completed = level.isCompleted
                    PickerRow(
                        label = level.label,
                        status = when {
                            level.isLocked -> R.string.lesson_topic_locked_label
                            completed -> R.string.lesson_topic_completed
                            level.isSelected -> R.string.lesson_level_selected
                            else -> R.string.lesson_topic_available
                        },
                        locked = level.isLocked,
                        marked = completed || level.isSelected,
                        enabled = !state.isLevelSwitching,
                        onClick = {
                            onDismiss()
                            onLevelSelected(level.levelId)
                        },
                    )
                }
            }
        }
    }
}

@Composable
private fun PickerRow(
    label: String,
    status: Int,
    locked: Boolean,
    marked: Boolean,
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    val colors = roundColors()
    val dark = isOwlaDarkTheme()
    Surface(
        color = colors.background,
        shape = RoundedCornerShape(12.dp),
        border = androidx.compose.foundation.BorderStroke(1.dp, colors.border),
    ) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 56.dp)
                .clickable(enabled = enabled && !locked, role = Role.Button, onClick = onClick)
                .padding(horizontal = 14.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(label, style = OwlaType.body, color = colors.ink)
                Text(
                    stringResource(status),
                    style = OwlaType.caption,
                    color = if (dark) OwlaColors.DarkTextSecondary else colors.accentInk,
                )
            }
            if (locked || marked) {
                Icon(
                    if (locked) Icons.Rounded.Lock else Icons.Rounded.Check,
                    null, tint = colors.accentInk,
                )
            }
        }
    }
}
