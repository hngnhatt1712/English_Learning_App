package com.nhom21.english_learning_app.features.auth

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.Quicksand
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme

internal val AuthDeepTeal = Color(0xFF036268)

/** The deep teal is unreadable on the dark theme (about 2:1), so dark screens use the brand teal. */
internal fun authAccent(isDark: Boolean): Color = if (isDark) OwlaColors.PrimaryBase else AuthDeepTeal

@Composable
internal fun authAccent(): Color = authAccent(isOwlaDarkTheme())

/** A text link with a touch area of at least 48dp, announced as a button. */
@Composable
internal fun AuthLink(
    text: String,
    onClick: () -> Unit,
    color: Color,
    fontSize: TextUnit,
    modifier: Modifier = Modifier,
    fontWeight: FontWeight = FontWeight.Bold,
    enabled: Boolean = true,
) {
    Text(
        text = text,
        fontSize = fontSize,
        fontWeight = fontWeight,
        fontFamily = Quicksand,
        color = color,
        textAlign = TextAlign.Center,
        modifier = modifier
            .sizeIn(minWidth = 48.dp, minHeight = 48.dp)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .wrapContentSize(),
    )
}
