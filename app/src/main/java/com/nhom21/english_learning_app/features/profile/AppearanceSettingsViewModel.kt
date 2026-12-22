package com.nhom21.english_learning_app.features.profile

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.datastore.AppearancePreferences
import com.nhom21.english_learning_app.core.datastore.AppearanceSettings
import com.nhom21.english_learning_app.domain.model.ThemeMode
import dagger.hilt.android.lifecycle.HiltViewModel
import java.io.IOException
import javax.inject.Inject
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

@HiltViewModel
internal class AppearanceSettingsViewModel @Inject constructor(
    private val preferences: AppearancePreferences,
) : ViewModel() {
    val settings = preferences.settings.stateIn(viewModelScope, SharingStarted.Eagerly, null)
    private val saving = MutableStateFlow(false)
    val isSaving = saving.asStateFlow()
    private val errors = Channel<Unit>(Channel.CONFLATED)
    val saveErrors = errors.receiveAsFlow()

    fun selectTheme(mode: ThemeMode) = saveIf({ it.themeMode != mode }) {
        preferences.setThemeMode(mode)
    }

    fun setSound(enabled: Boolean) = saveIf({ it.soundEnabled != enabled }) {
        preferences.setSoundEnabled(enabled)
    }

    fun setHaptics(enabled: Boolean) = saveIf({ it.hapticEnabled != enabled }) {
        preferences.setHapticEnabled(enabled)
    }

    private fun saveIf(
        changed: (AppearanceSettings) -> Boolean,
        persist: suspend () -> Unit,
    ) {
        val current = settings.value ?: return
        if (!changed(current) || !saving.compareAndSet(expect = false, update = true)) return
        viewModelScope.launch {
            try {
                persist()
            } catch (_: IOException) {
                errors.trySend(Unit)
            } finally {
                saving.value = false
            }
        }
    }
}
