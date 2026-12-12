package com.nhom21.english_learning_app.features.grammar.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material3.Icon
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.os.ConfigurationCompat
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.domain.model.GrammarLessonSummary
import com.nhom21.english_learning_app.domain.model.Level
import com.nhom21.english_learning_app.features.grammar.list.GrammarListMode
import com.nhom21.english_learning_app.features.grammar.list.isGrammarLocked
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.practiceColors
import java.text.NumberFormat
import java.util.Locale

@Composable
internal fun GrammarLessonCard(
    lesson: GrammarLessonSummary,
    level: Level?,
    mode: GrammarListMode,
    onLessonSelected: ((String) -> Unit)?,
) {
    val colors = practiceColors()
    val quiz = mode == GrammarListMode.QUIZ
    val locked = level?.isGrammarLocked == true
    val caption = OwlaType.caption.copy(fontSize = 14.sp)
    Surface(
        modifier = Modifier.fillMaxWidth(),
        color = colors.surface,
        shape = RoundedCornerShape(20.dp),
        border = BorderStroke(2.dp, colors.border),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(
                    Modifier.size(44.dp).background(
                        lerp(colors.surface, if (quiz) OwlaColors.SecondaryBase else PracticePalette.PrimaryFace, 0.18f),
                        RoundedCornerShape(12.dp),
                    ),
                    contentAlignment = Alignment.Center,
                ) {
                    Image(
                        painterResource(if (quiz) R.drawable.ic_grammar_quiz else R.drawable.ic_grammar),
                        contentDescription = null,
                        modifier = Modifier.size(28.dp),
                    )
                }
                Column(Modifier.weight(1f)) {
                    if (level != null) Text(level.name, color = colors.muted, style = caption)
                    Text(lesson.title, color = colors.ink, style = OwlaType.h2)
                }
            }
            if (quiz) {
                Text(grammarScoreLabel(lesson.bestScorePercent), color = colors.muted, style = caption)
            }
            if (onLessonSelected != null && !locked) {
                Owla3DButton(
                    text = stringResource(if (quiz) R.string.grammar_take_quiz else R.string.grammar_start_lesson),
                    onClick = { onLessonSelected(lesson.id) },
                    height = 56.dp,
                    textColor = OwlaColors.LightTextPrimary,
                )
            } else {
                Row(
                    Modifier.fillMaxWidth().background(colors.background, RoundedCornerShape(12.dp))
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        if (locked) Icons.Rounded.Lock else Icons.Rounded.Schedule,
                        contentDescription = null,
                        modifier = Modifier.size(16.dp),
                        tint = colors.muted,
                    )
                    Text(
                        stringResource(if (locked) R.string.grammar_level_locked_status else R.string.grammar_coming_soon),
                        color = colors.muted,
                        style = caption,
                    )
                }
            }
        }
    }
}

@Composable
private fun grammarScoreLabel(score: Double?): String {
    if (score == null) return stringResource(R.string.grammar_quiz_not_attempted)
    val locale = ConfigurationCompat.getLocales(LocalConfiguration.current)[0] ?: Locale.getDefault()
    val formatter = remember(locale) {
        NumberFormat.getPercentInstance(locale).apply { maximumFractionDigits = 1 }
    }
    return stringResource(R.string.grammar_quiz_best_score, formatter.format(score / 100))
}
