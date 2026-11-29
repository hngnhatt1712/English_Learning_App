package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

data class WordChipColors(val face: Color, val base: Color, val ink: Color)

object WordChipDefaults {
    @Composable
    fun colors(selected: Boolean, enabled: Boolean, correct: Boolean?): WordChipColors {
        val theme = roundColors()
        val ink = when (correct) {
            true -> theme.successInk
            false -> theme.dangerInk
            null -> if (selected) theme.accentInk else theme.ink
        }
        val face = when {
            correct != null || selected -> lerp(theme.surface, ink, 0.12f)
            !enabled -> lerp(theme.surface, theme.background, 0.6f)
            else -> theme.surface
        }
        return WordChipColors(face, if (selected || correct != null) ink else theme.border, ink)
    }
}

/** A state-hoisted word option. Feedback is supplied only after grading by the caller. */
@Composable
fun WordChip(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    selected: Boolean = false,
    enabled: Boolean = true,
    correct: Boolean? = null,
    accessibilityLabel: String = text,
    colors: WordChipColors = WordChipDefaults.colors(selected, enabled, correct),
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val depth = 3.dp
    val press by animateDpAsState(
        if (pressed && enabled) depth else 0.dp,
        if (pressed) tween(80, easing = LinearOutSlowInEasing) else spring(stiffness = 1500f),
        label = "WordChipPress",
    )
    val description = correct?.let {
        stringResource(if (it) R.string.answer_option_correct else R.string.answer_option_wrong)
    }
    val shape = RoundedCornerShape(11.dp)
    Box(
        modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp)
            .selectable(selected, interaction, indication = null, enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics(mergeDescendants = true) {
                contentDescription = accessibilityLabel
                description?.let { stateDescription = it }
            },
        contentAlignment = Alignment.Center,
    ) {
        Row(
            Modifier.background(colors.base, shape).padding(top = press, bottom = depth - press)
                .background(colors.face, shape).border(1.dp, colors.base, shape)
                .padding(horizontal = 10.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp, Alignment.CenterHorizontally),
        ) {
            Text(text, Modifier.weight(1f, fill = false), style = OwlaType.button,
                color = colors.ink, textAlign = TextAlign.Center)
            if (selected || correct != null) {
                Icon(
                    if (correct == false) Icons.Rounded.Close else Icons.Rounded.Check,
                    contentDescription = null, tint = colors.ink, modifier = Modifier.size(13.dp),
                )
            }
        }
    }
}
