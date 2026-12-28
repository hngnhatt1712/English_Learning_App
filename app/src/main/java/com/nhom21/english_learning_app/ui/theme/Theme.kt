package com.nhom21.english_learning_app.ui.theme

import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.platform.LocalContext
import com.nhom21.english_learning_app.core.ui.components.OwlaMotionProvider

private val LocalOwlaDarkTheme = staticCompositionLocalOf<Boolean?> { null }

@Composable
internal fun isOwlaDarkTheme(): Boolean = LocalOwlaDarkTheme.current ?: isSystemInDarkTheme()

private val DarkColorScheme = darkColorScheme(
    background = OwlaColors.DarkBackground,
    onBackground = OwlaColors.DarkTextPrimary,
    surface = OwlaColors.DarkSurface,
    onSurface = OwlaColors.DarkTextPrimary,
    primary = Purple80,
    secondary = PurpleGrey80,
    tertiary = Pink80
)

private val LightColorScheme = lightColorScheme(
    background = OwlaColors.LightBackground,
    onBackground = OwlaColors.LightTextPrimary,
    surface = OwlaColors.LightSurface,
    onSurface = OwlaColors.LightTextPrimary,
    primary = Purple40,
    secondary = PurpleGrey40,
    tertiary = Pink40

    /* Other default colors to override
    background = Color(0xFFFFFBFE),
    surface = Color(0xFFFFFBFE),
    onPrimary = Color.White,
    onSecondary = Color.White,
    onTertiary = Color.White,
    onBackground = Color(0xFF1C1B1F),
    onSurface = Color(0xFF1C1B1F),
    */
)

@Composable
fun English_Learning_AppTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    // Dynamic color is available on Android 12+
    dynamicColor: Boolean = true,
    content: @Composable () -> Unit
) {
    val colorScheme = when {
        dynamicColor && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S -> {
            val context = LocalContext.current
            if (darkTheme) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)
        }

        darkTheme -> DarkColorScheme
        else -> LightColorScheme
    }

    CompositionLocalProvider(LocalOwlaDarkTheme provides darkTheme) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = Typography,
            content = { OwlaMotionProvider(content) },
        )
    }
}
