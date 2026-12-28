package com.nhom21.english_learning_app.features.auth

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import org.junit.Assert.assertTrue
import org.junit.Test

class AuthAccentTest {
    @Test
    fun accentTextIsReadableOnEveryDarkBackground() {
        listOf(OwlaColors.DarkBackground, OwlaColors.DarkBackgroundAlt, OwlaColors.DarkSurface).forEach {
            assertReadable(authAccent(isDark = true), it)
        }
    }

    @Test
    fun accentTextIsReadableOnEveryLightBackground() {
        listOf(OwlaColors.LightBackground, OwlaColors.LightSurface).forEach {
            assertReadable(authAccent(isDark = false), it)
        }
    }

    /** The main buttons keep the deep teal in both themes, below a white label. */
    @Test
    fun whiteLabelIsReadableOnTheMainButton() = assertReadable(Color.White, AuthDeepTeal)

    private fun assertReadable(text: Color, background: Color) {
        val (dark, light) = listOf(text.luminance(), background.luminance()).sorted()
        val ratio = (light + 0.05f) / (dark + 0.05f)
        assertTrue("Contrast $ratio of $text on $background is below 4.5", ratio >= 4.5f)
    }
}
