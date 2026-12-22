package com.nhom21.english_learning_app.features.grammar.components

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.features.grammar.lesson.GrammarLessonStep
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.practiceColors

@Composable
internal fun GrammarStepper(step: GrammarLessonStep, modifier: Modifier = Modifier) {
    val colors = practiceColors()
    val caption = OwlaType.caption.copy(fontSize = 14.sp)
    val progress = stringResource(R.string.grammar_detail_step_progress, step.ordinal + 1)
    val current = stringResource(step.label)
    val announcement = stringResource(R.string.grammar_detail_step_announcement, progress, current)
    Column(
        modifier.fillMaxWidth().clearAndSetSemantics {
            contentDescription = announcement
            liveRegion = LiveRegionMode.Polite
        },
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(progress, color = colors.muted, style = caption)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            GrammarLessonStep.entries.forEach { item ->
                val active = item == step
                val completed = item.ordinal < step.ordinal
                Column(
                    Modifier.weight(1f),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Box(
                        Modifier.size(24.dp)
                            .border(2.dp, if (active || completed) PracticePalette.PrimaryFace else colors.base,
                                CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        when {
                            active -> Box(Modifier.size(12.dp).background(PracticePalette.PrimaryFace, CircleShape))
                            completed -> Icon(
                                Icons.Rounded.Check, contentDescription = null,
                                modifier = Modifier.size(16.dp), tint = colors.ink,
                            )
                        }
                    }
                    Text(
                        stringResource(item.label),
                        modifier = Modifier.padding(top = 4.dp),
                        color = if (active) colors.ink else colors.muted,
                        textAlign = TextAlign.Center,
                        style = caption,
                        fontWeight = if (active) FontWeight.Bold else null,
                    )
                }
            }
        }
    }
}

@get:StringRes
internal val GrammarLessonStep.label: Int
    get() = when (this) {
        GrammarLessonStep.EXPLANATION -> R.string.grammar_detail_explanation
        GrammarLessonStep.EXAMPLE -> R.string.grammar_detail_examples
        GrammarLessonStep.PRACTICE -> R.string.grammar_detail_practice
    }
