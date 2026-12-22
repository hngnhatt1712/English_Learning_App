package com.nhom21.english_learning_app.features.profile

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.preferencesOf
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.datastore.AppearancePreferences
import com.nhom21.english_learning_app.core.datastore.AppearanceSettings
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.ThemeMode
import java.io.IOException
import java.io.File
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.Rule
import org.junit.rules.TemporaryFolder

@OptIn(ExperimentalCoroutinesApi::class)
class AppearanceSettingsTest {
    @get:Rule val temporaryFolder = TemporaryFolder()

    @Test
    fun wronglyTypedKeysFallBackWithoutDiscardingValidDeviceSettings() = runTest {
        val store = InMemoryPreferencesDataStore(preferencesOf(
            intPreferencesKey("theme_mode") to 7,
            stringPreferencesKey("sound_enabled") to "invalid",
            intPreferencesKey("haptic_enabled") to 0,
        ))
        assertEquals(AppearanceSettings(), AppearancePreferences(store).settings.first())
        AppearancePreferences(store).setThemeMode(ThemeMode.DARK)
        assertEquals(ThemeMode.DARK, AppearancePreferences(store).themeMode.first())
    }

    @Test
    fun preferencesSurviveClosingAndReopeningARealDataStoreFile() = runTest {
        val file = File(temporaryFolder.root, "appearance.preferences_pb")
        val writerScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        try {
            val writer = AppearancePreferences(PreferenceDataStoreFactory.create(scope = writerScope) { file })
            writer.setThemeMode(ThemeMode.DARK)
            writer.setSoundEnabled(false)
            writer.setHapticEnabled(false)
        } finally {
            writerScope.coroutineContext[Job]!!.cancelAndJoin()
        }
        val readerScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        try {
            val reader = AppearancePreferences(PreferenceDataStoreFactory.create(scope = readerScope) { file })
            assertEquals(AppearanceSettings(ThemeMode.DARK, false, false), reader.settings.first())
        } finally {
            readerScope.coroutineContext[Job]!!.cancelAndJoin()
        }
    }

    @Test
    fun defaultsFollowSystemAndEnableSoundAndHaptics() = runTest {
        val preferences = AppearancePreferences(InMemoryPreferencesDataStore())
        assertEquals(ThemeMode.SYSTEM, preferences.themeMode.first())
        assertTrue(preferences.soundEnabled.first())
        assertTrue(preferences.hapticEnabled.first())
    }

    @Test
    fun unknownModeFallsBackToSystem() = runTest {
        val store = InMemoryPreferencesDataStore(preferencesOf(stringPreferencesKey("theme_mode") to "unexpected"))
        assertEquals(ThemeMode.SYSTEM, AppearancePreferences(store).themeMode.first())
    }

    @Test
    fun allModesArePersistedAndEmitted() = runTest {
        val store = InMemoryPreferencesDataStore()
        val preferences = AppearancePreferences(store)
        ThemeMode.entries.forEach { mode ->
            preferences.setThemeMode(mode)
            assertEquals(mode, AppearancePreferences(store).themeMode.first())
        }
    }

    @Test
    fun forcedModesOverrideSystemAndSystemModeFollowsIt() {
        assertFalse(ThemeMode.LIGHT.usesDarkTheme(true))
        assertTrue(ThemeMode.DARK.usesDarkTheme(false))
        assertFalse(ThemeMode.SYSTEM.usesDarkTheme(false))
        assertTrue(ThemeMode.SYSTEM.usesDarkTheme(true))
    }

    @Test
    fun soundAndHapticsAreIndependentAndSurviveSessionClear() = runTest {
        val store = InMemoryPreferencesDataStore()
        val preferences = AppearancePreferences(store)
        preferences.setThemeMode(ThemeMode.DARK)
        preferences.setSoundEnabled(false)
        assertTrue(preferences.hapticEnabled.first())
        preferences.setHapticEnabled(false)

        TokenManager(store).clearToken()

        assertEquals(AppearanceSettings(ThemeMode.DARK, false, false), preferences.settings.first())
        preferences.setSoundEnabled(true)
        assertTrue(preferences.soundEnabled.first())
        assertFalse(preferences.hapticEnabled.first())
    }

    @Test
    fun viewModelUpdatesAfterOneWriteAndIgnoresRepeatedSelection() = runTest {
        Dispatchers.setMain(StandardTestDispatcher(testScheduler))
        val store = CountingDataStore()
        val vm = AppearanceSettingsViewModel(AppearancePreferences(store))
        try {
            advanceUntilIdle()
            vm.selectTheme(ThemeMode.DARK)
            vm.selectTheme(ThemeMode.DARK)
            advanceUntilIdle()
            vm.selectTheme(ThemeMode.DARK)
            advanceUntilIdle()
            assertEquals(ThemeMode.DARK, vm.settings.value?.themeMode)
            assertEquals(1, store.writes)
        } finally {
            vm.viewModelScope.cancel()
            Dispatchers.resetMain()
        }
    }

    @Test
    fun failedWriteReleasesControlsAndEmitsError() = runTest {
        Dispatchers.setMain(StandardTestDispatcher(testScheduler))
        val store = CountingDataStore(failWrites = true)
        val vm = AppearanceSettingsViewModel(AppearancePreferences(store))
        try {
            advanceUntilIdle()
            vm.setHaptics(false)
            advanceUntilIdle()
            assertEquals(Unit, vm.saveErrors.first())
            assertFalse(vm.isSaving.value)
            assertTrue(vm.settings.value?.hapticEnabled == true)
        } finally {
            vm.viewModelScope.cancel()
            Dispatchers.resetMain()
        }
    }
}

private class CountingDataStore(
    private val memory: InMemoryPreferencesDataStore = InMemoryPreferencesDataStore(),
    private val failWrites: Boolean = false,
) : DataStore<Preferences> by memory {
    var writes = 0
        private set

    override suspend fun updateData(transform: suspend (t: Preferences) -> Preferences): Preferences {
        writes++
        if (failWrites) throw IOException("test write failure")
        return memory.updateData(transform)
    }
}
