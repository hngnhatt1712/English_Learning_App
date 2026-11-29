package com.nhom21.english_learning_app.features.round

import androidx.compose.runtime.Composable
import androidx.activity.compose.BackHandler
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.features.round.components.MatchingRepairIntro
import com.nhom21.english_learning_app.features.round.components.MatchingStatusScreen

/** Shared entry point; question UIs remain owned by their existing Round screens. */
@Composable
internal fun MistakeFixScreen(
    total: Int, onStart: () -> Unit, onSkip: () -> Unit, onExit: () -> Unit, invalidContent: Boolean = false,
) {
    if (invalidContent) {
        BackHandler(onBack = onSkip)
        MatchingStatusScreen(
            R.string.round2_invalid_content, R.string.round_repair_invalid,
            R.string.round3_view_result, onSkip, onSkip,
        )
    } else MatchingRepairIntro(total, onStart, onExit, onSkip)
}
