package com.nhom21.english_learning_app.features.profile

import com.nhom21.english_learning_app.R
import androidx.compose.ui.res.stringResource
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.BrightnessAuto
import androidx.compose.material.icons.filled.DarkMode
import androidx.compose.material.icons.filled.LightMode
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.domain.model.ThemeMode
import com.nhom21.english_learning_app.core.ui.components.LoadingSkeleton
import com.nhom21.english_learning_app.core.ui.components.SkeletonBlock
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.roundColors

@Composable
internal fun AppearanceSettingsScreen(
    onBack: () -> Unit,
    viewModel: AppearanceSettingsViewModel = hiltViewModel(),
) {
    val settings by viewModel.settings.collectAsStateWithLifecycle()
    val saving by viewModel.isSaving.collectAsStateWithLifecycle()
    val snackbar = remember { SnackbarHostState() }
    val colors = roundColors()
    val saveError = stringResource(R.string.profile_save_error)
    LaunchedEffect(viewModel, snackbar, saveError) {
        viewModel.saveErrors.collect {
            snackbar.showSnackbar(saveError)
        }
    }
    ProfileSettingsFrame(stringResource(R.string.profile_appearance_title), onBack, snackbar) {
        val current = settings
        if (current == null) {
            LoadingSkeleton(Modifier.fillMaxWidth(), shimmer = true) {
                repeat(5) { SkeletonBlock(60.dp, Modifier.fillMaxWidth(), 16.dp) }
            }
        } else {
            Text(stringResource(R.string.profile_appearance), Modifier.semantics { heading() }, style = OwlaType.h2, color = colors.ink)
            Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                ThemeChoice(stringResource(R.string.profile_theme_light), Icons.Filled.LightMode, current.themeMode == ThemeMode.LIGHT, !saving) {
                    viewModel.selectTheme(ThemeMode.LIGHT)
                }
                ThemeChoice(stringResource(R.string.profile_theme_dark), Icons.Filled.DarkMode, current.themeMode == ThemeMode.DARK, !saving) {
                    viewModel.selectTheme(ThemeMode.DARK)
                }
                ThemeChoice(stringResource(R.string.profile_theme_system), Icons.Filled.BrightnessAuto, current.themeMode == ThemeMode.SYSTEM, !saving) {
                    viewModel.selectTheme(ThemeMode.SYSTEM)
                }
            }
            Text(stringResource(R.string.profile_feedback), Modifier.semantics { heading() }, style = OwlaType.h2, color = colors.ink)
            PreferenceSwitch(stringResource(R.string.profile_sound), stringResource(R.string.profile_sound_hint), current.soundEnabled, !saving, viewModel::setSound)
            PreferenceSwitch(stringResource(R.string.profile_vibration), stringResource(R.string.profile_vibration_hint), current.hapticEnabled, !saving, viewModel::setHaptics)
        }
    }
}

@Composable
private fun ThemeChoice(
    title: String,
    icon: ImageVector,
    selected: Boolean,
    enabled: Boolean,
    choose: () -> Unit,
) {
    val colors = roundColors()
    val shape = RoundedCornerShape(20.dp)
    Surface(
        modifier = Modifier.fillMaxWidth().clip(shape)
            .selectable(selected = selected, enabled = enabled, role = Role.RadioButton, onClick = choose),
        color = if (selected) lerp(colors.surface, colors.primaryFace, 0.12f) else colors.surface,
        shape = shape,
        border = BorderStroke(2.dp, if (selected) colors.accentInk else colors.border),
    ) {
        Row(
            Modifier.heightIn(min = 56.dp).padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Icon(icon, contentDescription = null, tint = colors.accentInk)
            Text(title, Modifier.weight(1f), style = OwlaType.body, color = colors.ink)
            RadioButton(
                selected = selected,
                onClick = null,
                enabled = enabled,
                colors = RadioButtonDefaults.colors(selectedColor = colors.accentInk, unselectedColor = colors.accentInk),
            )
        }
    }
}

@Composable
private fun PreferenceSwitch(
    title: String,
    description: String,
    checked: Boolean,
    enabled: Boolean,
    onChange: (Boolean) -> Unit,
) {
    val colors = roundColors()
    val shape = RoundedCornerShape(20.dp)
    Surface(
        modifier = Modifier.fillMaxWidth().clip(shape)
            .toggleable(value = checked, enabled = enabled, role = Role.Switch, onValueChange = onChange),
        color = colors.surface,
        shape = shape,
        border = BorderStroke(2.dp, colors.border),
    ) {
        Row(
            Modifier.heightIn(min = 56.dp).padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(title, style = OwlaType.h2, color = colors.ink)
                Text(description, style = OwlaType.caption.copy(fontSize = 14.sp), color = colors.ink)
            }
            Switch(
                checked = checked,
                onCheckedChange = null,
                enabled = enabled,
                colors = SwitchDefaults.colors(
                    checkedTrackColor = colors.primaryFace,
                    checkedThumbColor = colors.primaryLabel,
                    uncheckedTrackColor = colors.surface,
                    uncheckedThumbColor = colors.accentInk,
                    uncheckedBorderColor = colors.accentInk,
                ),
            )
        }
    }
}
