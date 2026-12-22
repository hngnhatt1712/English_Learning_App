package com.nhom21.english_learning_app.features.vocabulary

import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.ErrorMapper
import com.nhom21.english_learning_app.core.ui.components.ErrorState
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors
import com.nhom21.english_learning_app.features.round.RoundWordImage

@Composable
internal fun QuizImage(url: String, modifier: Modifier) {
    RoundWordImage(url, modifier, stringResource(R.string.quiz_image_unavailable),
        loadingContent = { CircularProgressIndicator(Modifier.size(24.dp), color = roundColors().primaryFace) })
}

@Composable
internal fun QuizAction(label: String, onClick: () -> Unit, modifier: Modifier = Modifier,
    enabled: Boolean = true, loading: Boolean = false, secondary: Boolean = false) {
    val colors = roundColors()
    Owla3DButton(label, onClick, modifier, enabled = enabled, isLoading = loading,
        baseColor = if (secondary) colors.surface else colors.primaryFace,
        shadowColor = if (secondary) colors.border else colors.primaryBase,
        textColor = if (secondary) colors.ink else colors.primaryLabel,
        height = 56.dp, pressDepth = 6.dp, labelStyle = OwlaType.button)
}

@Composable
internal fun QuizPageHeader(onBack: () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onBack, Modifier.size(48.dp)) {
            Icon(Icons.AutoMirrored.Rounded.ArrowBack, stringResource(R.string.quiz_back), tint = roundColors().ink)
        }
        Text(stringResource(R.string.quiz_title), Modifier.weight(1f).semantics { heading() },
            color = roundColors().accentInk, style = OwlaType.h2, textAlign = TextAlign.Center)
        Spacer(Modifier.width(48.dp))
    }
}

@Composable
internal fun QuizError(error: ApiFailure?, invalidContent: Boolean = false) {
    if (error == null && !invalidContent) return
    val label = when {
        invalidContent -> R.string.quiz_data_error
        error?.type == ApiErrorType.NETWORK -> R.string.quiz_network_error
        error?.type in listOf(ApiErrorType.TOPIC_LOCKED, ApiErrorType.LEVEL_LOCKED, ApiErrorType.FORBIDDEN) -> R.string.quiz_locked_error
        error?.type == ApiErrorType.VALIDATION_ERROR && error.fieldErrors.any { it.field == "count" && it.code == "INVALID_VALUE" } -> R.string.quiz_count_error
        error?.type == ApiErrorType.VALIDATION_ERROR -> R.string.quiz_validation_error
        error?.type == ApiErrorType.INTERNAL_ERROR -> R.string.quiz_server_error
        else -> error?.let { ErrorMapper.map(it).message } ?: R.string.quiz_generic_error
    }
    val uiError = error?.let(ErrorMapper::map)
    if (uiError?.traceId != null) {
        ErrorState(uiError, inline = true)
    } else {
        Text(stringResource(label), Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
            color = roundColors().dangerInk, style = OwlaType.body)
    }
}
