package com.nhom21.english_learning_app.features.round

import androidx.compose.ui.res.pluralStringResource
import androidx.compose.runtime.Composable
import androidx.compose.material3.Text
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.features.round.components.Round5Artwork
import com.nhom21.english_learning_app.features.round.components.Round5Fact
import com.nhom21.english_learning_app.features.round.components.Round5Page
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import androidx.activity.compose.BackHandler
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.features.round.components.MatchingRepairIntro
import com.nhom21.english_learning_app.features.round.components.MatchingStatusScreen

/** Shared entry point; question UIs remain owned by their existing Round screens. */
@Composable
internal fun MistakeFixScreen(
    total: Int, onStart: () -> Unit, onSkip: () -> Unit, onExit: () -> Unit, invalidContent: Boolean = false,
    finalReview: Boolean = false,
) {
    if (invalidContent) {
        BackHandler(onBack = onSkip)
        MatchingStatusScreen(
            R.string.round2_invalid_content, R.string.round_repair_invalid,
            R.string.round3_view_result, onSkip, onSkip,
        )
    } else if (finalReview) {
        Round5Page(
            title = stringResource(R.string.round5_repair_title),
            actions = {
                RoundPrimaryButton(stringResource(R.string.round5_start_fix), onStart)
                RoundNeutralButton(stringResource(R.string.round3_view_result), onSkip)
            },
        ) {
            Round5Artwork(OwlaExpression.Encourage, pencil = true)
            Text(
                pluralStringResource(R.plurals.round5_fix_count, total, total),
                style = OwlaType.h1, color = roundColors().ink, textAlign = TextAlign.Center,
            )
            Text(
                stringResource(R.string.round5_fix_hint),
                style = OwlaType.body, color = roundColors().ink, textAlign = TextAlign.Center,
            )
            Round5Fact(stringResource(R.string.round5_fix_unchanged))
        }
    } else MatchingRepairIntro(total, onStart, onExit, onSkip)
}
