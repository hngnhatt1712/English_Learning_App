package com.nhom21.english_learning_app.features.round.components

import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.RoundColors
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import com.nhom21.english_learning_app.ui.theme.roundColors

/** Every Round 4 color. [round] also feeds the shared round components shown inside Round 4. */
internal data class Round4Palette(
    val round: RoundColors,
    val page: Color,
    val muted: Color,
    val mint: Color,
    val prompt: Color,
    val promptBorder: Color,
    val inputBorder: Color,
    val chipBorder: Color,
    val chipDisabled: Color,
    val chipSelected: Color,
    val chipSelectedBorder: Color,
    val chipCorrect: Color,
    val chipWrong: Color,
    val chipWrongBorder: Color,
    val feedbackCorrect: Color,
    val feedbackWrong: Color,
    val feedbackWrongBorder: Color,
    val buttonDisabled: Color,
    val buttonChecking: Color,
    val buttonDisabledInk: Color,
) {
    val dangerFace = Color(0xFF9A4242)
    val dangerBase = Color(0xFF713131)
}

private val LightApplication = Round4Palette(
    round = RoundColors(
        background = Color(0xFFEAF4F3),
        surface = Color.White,
        ink = Color(0xFF183439),
        accentInk = Color(0xFF005E57),
        border = Color(0xFFC9DFD2),
        primaryFace = Color(0xFF007C72),
        primaryBase = Color(0xFF006158),
        primaryLabel = Color.White,
        successInk = Color(0xFF226747),
        dangerInk = Color(0xFF9A4242),
    ),
    page = Color(0xFFFCF9F0),
    muted = Color(0xFF4F6766),
    mint = Color(0xFFE7F3EB),
    prompt = Color(0xFFF4EEDD),
    promptBorder = Color(0xFFECE2CD),
    inputBorder = Color(0xFF007C72),
    chipBorder = Color(0xFFD8D2C1),
    chipDisabled = Color(0xFFEEEEE8),
    chipSelected = Color(0xFFC7ECE1),
    chipSelectedBorder = Color(0xFF93C9B9),
    chipCorrect = Color(0xFFD6EFE1),
    chipWrong = Color(0xFFF4DAD6),
    chipWrongBorder = Color(0xFFDBA5A1),
    feedbackCorrect = Color(0xFFE8F5EA),
    feedbackWrong = Color(0xFFF8E9E4),
    feedbackWrongBorder = Color(0xFFE8C1B8),
    buttonDisabled = Color(0xFFB4C5BC),
    buttonChecking = Color(0xFF8EC7BD),
    buttonDisabledInk = Color(0xFF005E57),
)

/** The dark variant only blends the shared round tokens, so Round 4 matches the other rounds. */
private fun darkApplication(round: RoundColors): Round4Palette {
    val muted = lerp(round.ink, round.surface, 0.25f)
    return Round4Palette(
        // Round 4 sets small red text on red tints; the shared red alone stays under 4.5:1 there.
        round = round.copy(dangerInk = lerp(round.dangerInk, round.ink, 0.35f)),
        page = round.background,
        muted = muted,
        mint = lerp(round.surface, round.primaryFace, 0.12f),
        prompt = lerp(round.surface, OwlaColors.SecondaryBase, 0.10f),
        promptBorder = round.border,
        inputBorder = round.primaryFace,
        chipBorder = round.border,
        chipDisabled = round.background,
        chipSelected = lerp(round.surface, round.primaryFace, 0.30f),
        chipSelectedBorder = round.primaryFace,
        chipCorrect = lerp(round.surface, round.successInk, 0.18f),
        chipWrong = lerp(round.surface, round.dangerInk, 0.18f),
        chipWrongBorder = lerp(round.surface, round.dangerInk, 0.60f),
        feedbackCorrect = lerp(round.surface, round.successInk, 0.15f),
        feedbackWrong = lerp(round.surface, round.dangerInk, 0.15f),
        feedbackWrongBorder = lerp(round.surface, round.dangerInk, 0.60f),
        buttonDisabled = round.border,
        buttonChecking = round.primaryFace,
        buttonDisabledInk = muted,
    )
}

internal val round4Palette: Round4Palette
    @Composable get() = if (isOwlaDarkTheme()) darkApplication(roundColors()) else LightApplication
