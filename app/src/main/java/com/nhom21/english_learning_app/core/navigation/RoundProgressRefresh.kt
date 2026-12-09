package com.nhom21.english_learning_app.core.navigation

import androidx.lifecycle.SavedStateHandle
import com.nhom21.english_learning_app.domain.model.RoundResult
import java.util.UUID
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/** Internal navigation message, stored as a String in SavedStateHandle (not an API DTO). */
@Serializable
data class RoundProgressRefresh(
    val roundIds: List<String> = emptyList(),
    val refreshTopics: Boolean = true,
    val refreshLevels: Boolean = true,
    val eventId: String = UUID.randomUUID().toString(),
) {
    fun merge(newer: RoundProgressRefresh) = newer.copy(
        roundIds = (roundIds + newer.roundIds).distinct(),
        refreshTopics = refreshTopics || newer.refreshTopics,
        refreshLevels = refreshLevels || newer.refreshLevels,
    )

    fun encode(): String = codec.encodeToString(this)

    companion object {
        private val codec = Json { ignoreUnknownKeys = true }
        const val KEY = "submittedRoundProgress"

        fun decode(value: String?): RoundProgressRefresh? = value?.let {
            try { codec.decodeFromString<RoundProgressRefresh>(it) } catch (_: IllegalArgumentException) { null }
        }

        fun from(result: RoundResult): RoundProgressRefresh = with(result.unlocks) {
            RoundProgressRefresh(
                roundIds = listOf(result.roundId),
                refreshTopics = topicCompleted || nextTopicId != null || levelCompleted || nextLevelId != null,
                refreshLevels = levelCompleted || nextLevelId != null,
            )
        }

        fun legacy(roundId: String) = RoundProgressRefresh(roundIds = listOf(roundId))

        fun consume(handle: SavedStateHandle): RoundProgressRefresh? {
            val raw = handle.remove<String>(KEY)
            val oldRound = handle.remove<String>("submittedRound")
            return decode(raw) ?: oldRound?.let(::legacy) ?: raw?.let { RoundProgressRefresh() }
        }
    }
}
