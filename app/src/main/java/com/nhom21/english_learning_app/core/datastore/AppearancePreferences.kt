package com.nhom21.english_learning_app.core.datastore

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.core.stringPreferencesKey
import com.nhom21.english_learning_app.domain.model.ThemeMode
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.retryWhen

data class AppearanceSettings(
    val themeMode: ThemeMode = ThemeMode.SYSTEM,
    val soundEnabled: Boolean = true,
    val hapticEnabled: Boolean = true,
)

/** Device-wide preferences. Session changes only remove session keys from this DataStore. */
@Singleton
class AppearancePreferences @Inject constructor(private val dataStore: DataStore<Preferences>) {
    val settings: Flow<AppearanceSettings> = dataStore.data
        .retryWhen { cause, attempt ->
            if (cause !is IOException) return@retryWhen false
            if (attempt == 0L) emit(emptyPreferences())
            delay(1_000)
            true
        }
        .map { values ->
            // Read untyped values defensively: a legacy/wrongly typed key must not
            // crash startup or discard other device preferences (including session keys).
            val stored = values.asMap()
            AppearanceSettings(
                themeMode = ThemeMode.fromStoredValue(stored[THEME_MODE] as? String),
                soundEnabled = stored[SOUND_ENABLED] as? Boolean ?: true,
                hapticEnabled = stored[HAPTIC_ENABLED] as? Boolean ?: true,
            )
        }
        .distinctUntilChanged()

    val themeMode: Flow<ThemeMode> = settings.map { it.themeMode }.distinctUntilChanged()
    val soundEnabled: Flow<Boolean> = settings.map { it.soundEnabled }.distinctUntilChanged()
    val hapticEnabled: Flow<Boolean> = settings.map { it.hapticEnabled }.distinctUntilChanged()

    suspend fun setThemeMode(mode: ThemeMode) {
        dataStore.edit { it[THEME_MODE] = mode.name }
    }

    suspend fun setSoundEnabled(enabled: Boolean) {
        dataStore.edit { it[SOUND_ENABLED] = enabled }
    }

    suspend fun setHapticEnabled(enabled: Boolean) {
        dataStore.edit { it[HAPTIC_ENABLED] = enabled }
    }

    private companion object {
        val THEME_MODE = stringPreferencesKey("theme_mode")
        val SOUND_ENABLED = booleanPreferencesKey("sound_enabled")
        val HAPTIC_ENABLED = booleanPreferencesKey("haptic_enabled")
    }
}
