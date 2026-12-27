package com.nhom21.english_learning_app.features.review

import androidx.compose.ui.res.pluralStringResource
import androidx.compose.material3.Text
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.ui.Alignment
import androidx.compose.ui.res.painterResource
import androidx.compose.runtime.Composable
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.res.stringResource
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.core.ui.components.OwlaCelebration
import com.nhom21.english_learning_app.core.ui.components.OwlaCelebrationHeadroom
import com.nhom21.english_learning_app.R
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
    data: RoundCompletionState? = null,
    onRetryData: (() -> Unit)? = null,
    celebration: Boolean? = true,
) {
    Round5Page(
        title = stringResource(R.string.round5_topic_complete),
        actions = {
            if (onContinue != null) {
                RoundPrimaryButton(stringResource(R.string.round3_continue), onContinue, enabled = data?.navigating != true)
            } else if (onNextTopic != null) {
                RoundPrimaryButton(stringResource(if (data?.navigationError != null) R.string.round5_completion_retry else R.string.round5_next_topic),
                    onNextTopic, enabled = data == null || (data.canOpenTopic && !data.navigating))
            }
            RoundNeutralButton(stringResource(R.string.round_back_to_lesson), onBackToLesson)
        },
    ) {
        MilestoneCelebration("topic", celebration, chest = true)
        topicName?.takeIf { it.isNotBlank() }?.let {
            Text(it, style = OwlaType.display, color = roundColors().ink, textAlign = TextAlign.Center)
        }
        topicStars?.let { Round5Fact(stringResource(R.string.round5_topic_stars, it), highlight = true) }
        CompletionDataFacts(data, onRetryData)
        repaired?.let { Round5Fact(pluralStringResource(R.plurals.round_repair_progress, it.total, it.count, it.total)) }
    }
}

@Composable
internal fun LevelUnlockScreen(
    levelName: String?,
    onNextLevel: (() -> Unit)?,
    onBackToLesson: () -> Unit,
    completedLevel: Boolean = false,
    data: RoundCompletionState? = null,
    onRetryData: (() -> Unit)? = null,
    celebration: Boolean? = true,
) {
    Round5Page(
        title = stringResource(if (completedLevel) R.string.round2_level_progress else R.string.round5_level_unlock),
        actions = {
            onNextLevel?.let {
                RoundPrimaryButton(stringResource(if (data?.navigationError != null) R.string.round5_completion_retry else R.string.round5_next_level),
                    it, enabled = data == null || (data.canOpenLevel && !data.navigating))
            }
            RoundNeutralButton(stringResource(R.string.round_back_to_lesson), onBackToLesson)
        },
    ) {
        MilestoneCelebration("level", celebration)
        Round5Fact(stringResource(if (completedLevel) R.string.round5_completed_badge else R.string.round5_level_badge), highlight = true)
        levelName?.takeIf { it.isNotBlank() }?.let {
            Text(
                stringResource(if (completedLevel) R.string.round5_completed_level_named else R.string.round5_level_unlocked_named, it), style = OwlaType.display,
                color = roundColors().ink, textAlign = TextAlign.Center,
            )
        }
        CompletionDataFacts(data, onRetryData)
    }
}

@Composable
private fun CompletionDataFacts(data: RoundCompletionState?, onRetry: (() -> Unit)?) {
    if (data?.loading == true || data?.navigating == true) Round5Fact(stringResource(R.string.round5_completion_loading))
    if (data?.error != null) {
        Round5Fact(stringResource(R.string.round5_completion_error))
        if (onRetry != null) RoundNeutralButton(stringResource(R.string.round5_completion_retry), onRetry,
            enabled = !data.loading && !data.navigating)
    }
    if (data?.navigationError != null) Round5Fact(stringResource(R.string.round5_completion_navigation_error))
}

/** [playIntro] is null until the page knows whether its celebration was already shown. */
@Composable
private fun MilestoneCelebration(page: String, playIntro: Boolean?, chest: Boolean = false) {
    val size = 168.dp
    Box(contentAlignment = Alignment.BottomCenter) {
        if (playIntro == null) Spacer(Modifier.height(size + OwlaCelebrationHeadroom))
        else OwlaCelebration(page, owlaSize = size, playIntro = playIntro)
        if (chest) Image(painterResource(R.drawable.ic_reward_chest), null, Modifier.offset(x = 84.dp).size(50.dp))
    }
}
