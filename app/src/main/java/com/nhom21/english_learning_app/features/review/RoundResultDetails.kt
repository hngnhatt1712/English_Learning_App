package com.nhom21.english_learning_app.features.review

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

/** Shared facts only; existing Result screens keep their mascot, stars, actions and layout. */
@Composable
internal fun RoundResultDetails(
    result: RoundResultPresentation,
    modifier: Modifier = Modifier,
    ink: Color = roundColors().ink,
    scoreStyle: TextStyle = OwlaType.h2,
    detailStyle: TextStyle = OwlaType.body,
    showCounts: Boolean = true,
) {
    val score = stringResource(if (result.passed) R.string.round_result_passed_score else R.string.round_result_failed_score, result.score)
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(score, Modifier.semantics { contentDescription = score }, style = scoreStyle, color = ink, textAlign = TextAlign.Center)
        if (showCounts) Text(stringResource(R.string.round_result_units, result.correctCount, result.totalQuestions), style = detailStyle, color = ink)
        result.bestStars?.let { Text(stringResource(R.string.lesson_best_stars, it), style = detailStyle, color = ink) }
        if (result.isNewBest) Text(stringResource(R.string.round_result_new_best), style = detailStyle, color = ink)
        result.repaired?.let { Text(stringResource(R.string.round_repair_progress, it.count, it.total), style = detailStyle, color = ink) }
        result.streakDays?.let { Text(stringResource(R.string.round2_streak, it), style = detailStyle, color = ink) }
        result.unlock?.let { unlock ->
            val message = when (unlock) {
                ResultUnlock.Round -> R.string.round2_round_unlocked
                ResultUnlock.Topic -> R.string.round_result_topic_unlocked
                ResultUnlock.Level -> R.string.round_result_level_unlocked
                ResultUnlock.TopicCompleted -> R.string.round2_topic_progress
                ResultUnlock.LevelCompleted -> R.string.round2_level_progress
            }
            Text(stringResource(message), style = detailStyle, color = ink, textAlign = TextAlign.Center)
        }
    }
}
