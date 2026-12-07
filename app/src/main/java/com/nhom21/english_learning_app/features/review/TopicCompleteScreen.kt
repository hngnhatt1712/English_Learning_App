package com.nhom21.english_learning_app.features.review

import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.res.stringResource
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.features.round.components.Round5Artwork
import com.nhom21.english_learning_app.features.round.components.Round5Fact
import com.nhom21.english_learning_app.features.round.components.Round5Page
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun TopicCompleteScreen(
    topicName: String?,
    topicStars: Int?,
    repaired: RepairedItems?,
    onNextTopic: (() -> Unit)?,
    onBackToLesson: () -> Unit,
    onContinue: (() -> Unit)? = null,
) {
    Round5Page(
        title = stringResource(R.string.round5_topic_complete),
        actions = {
            if (onContinue != null) {
                RoundPrimaryButton(stringResource(R.string.round3_continue), onContinue)
            } else if (onNextTopic != null) {
                RoundPrimaryButton(stringResource(R.string.round5_next_topic), onNextTopic)
            }
            RoundNeutralButton(stringResource(R.string.round_back_to_lesson), onBackToLesson)
        },
    ) {
        Round5Artwork(OwlaExpression.Celebrate, chest = true, celebrationMillis = 2_000)
        topicName?.takeIf { it.isNotBlank() }?.let {
            Text(it, style = OwlaType.display, color = roundColors().ink, textAlign = TextAlign.Center)
        }
        topicStars?.let { Round5Fact(stringResource(R.string.round5_topic_stars, it), highlight = true) }
        repaired?.let { Round5Fact(stringResource(R.string.round_repair_progress, it.count, it.total)) }
    }
}

@Composable
internal fun LevelUnlockScreen(
    levelName: String?,
    onNextLevel: (() -> Unit)?,
    onBackToLesson: () -> Unit,
) {
    Round5Page(
        title = stringResource(R.string.round5_level_unlock),
        actions = {
            onNextLevel?.let {
                RoundPrimaryButton(stringResource(R.string.round5_next_level), it)
            }
            RoundNeutralButton(stringResource(R.string.round_back_to_lesson), onBackToLesson)
        },
    ) {
        Round5Artwork(OwlaExpression.Celebrate, celebrationMillis = 2_000)
        Round5Fact(stringResource(R.string.round5_level_badge), highlight = true)
        levelName?.takeIf { it.isNotBlank() }?.let {
            Text(
                stringResource(R.string.round5_level_unlocked_named, it), style = OwlaType.display,
                color = roundColors().ink, textAlign = TextAlign.Center,
            )
        }
    }
}
