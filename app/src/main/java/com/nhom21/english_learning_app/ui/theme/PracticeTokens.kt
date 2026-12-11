package com.nhom21.english_learning_app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

/** Owla design-system sections 3 and 10; scoped here to avoid restyling existing screens. */
internal data class PracticeColors(
    val background: Color,
    val surface: Color,
    val ink: Color,
    val muted: Color,
    val border: Color,
    val base: Color,
    val lockedFace: Color,
    val lockedBase: Color,
)

/** Canonical action pairs from Owla v2.1 section 3.1, scoped to Practice/Flashcard. */
internal object PracticePalette {
    val PrimaryFace = Color(0xFF1AA69D)
    val PrimaryShadow = Color(0xFF12807A)
    val AccentFace = OwlaColors.ReviewAccent
    val AccentShadow = Color(0xFFC9441B)
    val SuccessFace = Color(0xFF49A902)
    val SuccessShadow = Color(0xFF337F00)
    val Ink = Color(0xFF1F2933)
    val DarkInk = Color(0xFFF1F5F9)
}

internal object PracticeDimens {
    val gutter = 16.dp
    val itemGap = 16.dp
    val sectionGap = 24.dp
    val corner = 28.dp
    val depth = 6.dp
    val tileMinHeight = 112.dp
    val icon = 64.dp
    val maxWidth = 640.dp
}

@Composable
internal fun practiceColors(): PracticeColors = if (isSystemInDarkTheme()) {
    PracticeColors(
        OwlaColors.DarkBackground, OwlaColors.DarkSurface, PracticePalette.DarkInk,
        Color(0xFF9FB0BD), Color(0xFF37464F), Color(0xFF37464F),
        Color(0xFF3A4753), Color(0xFF2C3843),
    )
} else {
    PracticeColors(
        OwlaColors.LightBackground, OwlaColors.LightSurface, PracticePalette.Ink,
        Color(0xFF4B5563), Color(0xFFD5DDE2), Color(0xFFAEB8BF),
        Color(0xFFCBD3D9), Color(0xFFAEB8BF),
    )
}
