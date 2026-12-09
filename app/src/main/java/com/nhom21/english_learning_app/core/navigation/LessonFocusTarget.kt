package com.nhom21.english_learning_app.core.navigation

import androidx.lifecycle.SavedStateHandle
import java.util.UUID
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/** Internal destination for returning to the existing Lesson entry, never a new Round route. */
@Serializable
data class LessonFocusTarget(val levelId: String, val topicId: String, val eventId: String = UUID.randomUUID().toString()) {
    fun encode(): String = Json.encodeToString(this)

    companion object {
        const val KEY = "completionLessonTarget"
        fun decode(raw: String?): LessonFocusTarget? = raw?.let {
            try { Json.decodeFromString<LessonFocusTarget>(it) } catch (_: IllegalArgumentException) { null }
        }
        fun consume(handle: SavedStateHandle) = decode(handle.remove<String>(KEY))
    }
}
