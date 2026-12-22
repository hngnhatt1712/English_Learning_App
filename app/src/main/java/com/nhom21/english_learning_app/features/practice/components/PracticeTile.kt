package com.nhom21.english_learning_app.features.practice.components

import androidx.annotation.DrawableRes
import androidx.compose.animation.core.LinearOutSlowInEasing
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticeDimens
import com.nhom21.english_learning_app.ui.theme.practiceColors

/** One merged button, including the base. The moving face never changes layout bounds. */
@Composable
fun PracticeTile(
    title: String,
    subtitle: String,
    @DrawableRes iconRes: Int,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    dueCount: Int? = null,
    statusLabel: String? = null,
) {
    val colors = practiceColors()
    val supportingInk = if (enabled) colors.muted else colors.ink
    val shape = RoundedCornerShape(PracticeDimens.corner)
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    // Compose's duration scale also snaps this transition when system animations are disabled.
    val offset by animateDpAsState(
        if (pressed && enabled) PracticeDimens.depth else 0.dp,
        tween(if (pressed) 80 else 120, easing = LinearOutSlowInEasing), label = "Practice tile press",
    )
    Box(
        modifier.fillMaxWidth()
            .clickable(interactionSource = interaction, indication = null, enabled = enabled,
                role = Role.Button, onClick = onClick)
            .padding(bottom = PracticeDimens.depth),
    ) {
        Box(Modifier.matchParentSize().offset(y = PracticeDimens.depth)
            .background(if (enabled) colors.base else colors.lockedBase, shape))
        Row(
            Modifier.offset(y = offset).fillMaxWidth()
                .background(if (enabled) colors.surface else colors.lockedFace, shape)
                .border(2.dp, colors.border, shape)
                .heightIn(min = PracticeDimens.tileMinHeight).padding(PracticeDimens.gutter),
            horizontalArrangement = Arrangement.spacedBy(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(title, style = OwlaType.h2.copy(fontSize = 20.sp), color = colors.ink)
                Text(subtitle, style = OwlaType.caption.copy(fontSize = 14.sp), color = supportingInk)
                if (dueCount != null && dueCount > 0) {
                    Row(verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Box(Modifier.size(8.dp).background(OwlaColors.ReviewAccent, CircleShape))
                        Text(if (dueCount == 1) stringResource(R.string.practice_one_word_due)
                            else pluralStringResource(R.plurals.practice_words_due, dueCount, dueCount),
                            style = OwlaType.caption.copy(fontSize = 14.sp, fontWeight = FontWeight.SemiBold),
                            color = colors.ink)
                    }
                } else if (dueCount == 0) {
                    Text(stringResource(R.string.practice_caught_up),
                        style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.muted)
                }
                statusLabel?.let {
                    Text(it, style = OwlaType.caption.copy(fontSize = 14.sp), color = supportingInk)
                }
            }
            Image(painterResource(iconRes), contentDescription = null,
                modifier = Modifier.size(PracticeDimens.icon))
        }
    }
}
