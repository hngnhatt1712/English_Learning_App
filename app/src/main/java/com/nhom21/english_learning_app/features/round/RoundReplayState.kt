package com.nhom21.english_learning_app.features.round

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.unit.dp
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.window.DialogProperties
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.features.round.components.RoundNeutralButton
import com.nhom21.english_learning_app.features.round.components.RoundPrimaryButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

/** Replay is a separate GET operation; the submitted result stays usable on failure. */
internal data class RoundReplayState(val loading: Boolean = false, val error: ApiErrorType? = null)

@Composable
internal fun RoundReplayDialog(state: RoundReplayState, retry: () -> Unit, dismiss: () -> Unit, exit: () -> Unit) {
    if (!state.loading && state.error == null) return
    val colors = roundColors()
    AlertDialog(
        onDismissRequest = if (state.loading) exit else dismiss,
        properties = DialogProperties(dismissOnClickOutside = false),
        containerColor = colors.surface,
        title = { Text(stringResource(R.string.round_replay_title), style = OwlaType.h2, color = colors.ink) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (state.loading) CircularProgressIndicator(color = colors.primaryFace)
                Text(stringResource(when {
                    state.loading -> R.string.round_replay_loading
                    state.error == ApiErrorType.ROUND_LOCKED -> R.string.round_locked
                    else -> R.string.round_replay_error
                }), style = OwlaType.body, color = colors.ink)
            }
        },
        confirmButton = {
            if (!state.loading && state.error != ApiErrorType.ROUND_LOCKED) {
                RoundPrimaryButton(stringResource(R.string.round_retry), retry)
            }
        },
        dismissButton = {
            if (!state.loading) RoundNeutralButton(stringResource(R.string.round_replay_keep_result), dismiss)
        },
    )
}
