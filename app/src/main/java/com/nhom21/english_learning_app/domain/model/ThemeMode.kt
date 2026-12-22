package com.nhom21.english_learning_app.domain.model

enum class ThemeMode {
    LIGHT, DARK, SYSTEM;

    fun usesDarkTheme(systemDark: Boolean): Boolean = when (this) {
        LIGHT -> false
        DARK -> true
        SYSTEM -> systemDark
    }

    companion object {
        fun fromStoredValue(value: String?): ThemeMode =
            entries.firstOrNull { it.name == value } ?: SYSTEM
    }
}
