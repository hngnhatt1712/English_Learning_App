package com.nhom21.english_learning_app.features.round.components

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.OwlaExpression
import com.nhom21.english_learning_app.core.ui.components.OwlaHeaderLogo
import com.nhom21.english_learning_app.core.ui.components.OwlaMascot
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.RoundColors
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun round5Colors(): RoundColors {
    val deepTeal = Color(0xFF036268)
    val colors = roundColors().copy(
        primaryFace = OwlaColors.PrimaryShadow,
        primaryBase = deepTeal,
        primaryLabel = Color.White,
    )
    if (isOwlaDarkTheme()) return colors
    return colors.copy(
        background = lerp(OwlaColors.LightSurface, OwlaColors.SecondaryBase, 0.10f),
        surface = lerp(OwlaColors.LightSurface, OwlaColors.SecondaryBase, 0.03f),
        ink = lerp(OwlaColors.LightTextPrimary, deepTeal, 0.25f),
        accentInk = deepTeal,
    )
}

@Composable
internal fun Round5Header(
    number: Int,
    total: Int,
    stars: Int,
    onExit: () -> Unit,
    repairCaption: String? = null,
    completed: Int = number - 1,
    progressTotal: Int = total,
) {
    val colors = roundColors()
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        RoundCloseButton(onExit)
        Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                OwlaHeaderLogo(Modifier.size(24.dp))
                Text(
                    if (repairCaption == null) stringResource(R.string.round5_header, number, total)
                    else stringResource(R.string.round5_repair_title),
                    Modifier.semantics { heading() },
                    style = OwlaType.h2,
                    color = colors.accentInk,
                    textAlign = TextAlign.Center,
                )
            }
            RoundStarProgressBar(
                completed = completed,
                total = progressTotal,
                caption = repairCaption,
                stars = stars,
                isRepair = repairCaption != null,
            )
        }
    }
}

@Composable
internal fun Round5Page(
    title: String,
    actions: @Composable ColumnScope.() -> Unit,
    contentSpacing: Dp = 12.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = roundColors()
    Box(
        Modifier.fillMaxSize().background(colors.background).safeDrawingPadding(),
        contentAlignment = Alignment.TopCenter,
    ) {
        Column(Modifier.widthIn(max = 480.dp).fillMaxSize().padding(horizontal = 16.dp, vertical = 8.dp)) {
            Text(
                title, Modifier.fillMaxWidth().semantics { heading() },
                style = OwlaType.h2, color = colors.accentInk, textAlign = TextAlign.Center,
            )
            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(vertical = 12.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(contentSpacing, Alignment.CenterVertically),
                content = content,
            )
            Column(verticalArrangement = Arrangement.spacedBy(8.dp), content = actions)
        }
    }
}

@Composable
internal fun Round5Fact(label: String, highlight: Boolean = false) {
    val colors = roundColors()
    val tint = if (highlight) OwlaColors.SecondaryBase else colors.primaryFace
    Text(
        label,
        Modifier.fillMaxWidth().background(lerp(colors.surface, tint, 0.13f), RoundedCornerShape(12.dp))
            .padding(horizontal = 12.dp, vertical = 6.dp),
        style = OwlaType.body, color = colors.ink, textAlign = TextAlign.Center,
    )
}

@Composable
internal fun Round5Artwork(
    expression: OwlaExpression,
    chest: Boolean = false,
    pencil: Boolean = false,
) {
    Box(
        Modifier.size(width = 212.dp, height = 144.dp),
        contentAlignment = Alignment.Center,
    ) {
        OwlaMascot(expression, Modifier.size(144.dp), animationsEnabled = false)
        if (chest) {
            Image(
                painterResource(R.drawable.ic_reward_chest), null,
                Modifier.align(Alignment.BottomEnd).padding(end = 12.dp).size(50.dp),
            )
        }
        if (pencil) {
            Icon(
                Icons.Rounded.Edit, null,
                Modifier.align(Alignment.CenterEnd).padding(end = 28.dp).size(34.dp),
                tint = OwlaColors.SecondaryShadow,
            )
        }
    }
}
