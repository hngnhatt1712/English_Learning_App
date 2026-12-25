package com.nhom21.english_learning_app.features.flashcard

import androidx.annotation.StringRes
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.EmptyState
import com.nhom21.english_learning_app.core.ui.components.*
import com.nhom21.english_learning_app.features.round.Round1Audio
import com.nhom21.english_learning_app.features.round.rememberRound1Audio
import com.nhom21.english_learning_app.ui.theme.*

@Composable
internal fun FlashcardAction(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    Owla3DButton(text, onClick, modifier, baseColor = PracticePalette.PrimaryFace,
        shadowColor = PracticePalette.PrimaryShadow, textColor = OwlaColors.LightSurface,
        height = 56.dp, enabled = enabled, labelStyle = OwlaType.button.copy(fontSize = 18.sp))
}

@Composable
internal fun rememberFlashcardAudio(): Round1Audio = rememberRound1Audio(null)

@Composable
internal fun FlashcardAudioButton(word: String, url: String, player: Round1Audio, @StringRes spokenLabel: Int = R.string.flashcard_play) {
    val label = stringResource(spokenLabel, word)
    val state = if (player.isSource(url)) player.state else VocabularyAudioState.Ready
    val status = stringResource(when (state) {
        VocabularyAudioState.Playing -> R.string.flashcard_audio_playing
        VocabularyAudioState.Loading -> R.string.flashcard_audio_loading
        VocabularyAudioState.Error, VocabularyAudioState.Unavailable -> R.string.flashcard_audio_failed
        VocabularyAudioState.Ready -> R.string.flashcard_audio_ready
    })
    IconButton(onClick = { player.play(url) }, modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp)
        .semantics { contentDescription = label; stateDescription = status }) {
        Icon(Icons.AutoMirrored.Rounded.VolumeUp, null, tint = practiceColors().ink)
    }
}

@Composable
internal fun FlashcardEmpty(title: String, description: String, onLesson: () -> Unit, complete: Boolean = false) {
    if (complete) {
        val colors = practiceColors()
        Column(
            Modifier.fillMaxWidth().padding(vertical = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            OwlaMascot(OwlaExpression.Happy, Modifier.size(160.dp))
            Text(title, style = OwlaType.h1, color = colors.ink, textAlign = TextAlign.Center)
            Text(description, style = OwlaType.body.copy(fontWeight = FontWeight.Medium),
                color = colors.muted, textAlign = TextAlign.Center)
            FlashcardAction(stringResource(R.string.flashcard_continue), onLesson)
        }
        return
    }
    EmptyState(
        title = title,
        modifier = Modifier.padding(vertical = 24.dp),
        description = description,
        actionLabel = stringResource(R.string.flashcard_go_lesson),
        onAction = onLesson,
        artSize = 160.dp,
    )
}
