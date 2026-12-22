package com.nhom21.english_learning_app.features.lesson

import com.nhom21.english_learning_app.core.ui.components.PathNodeState

data class LessonUnlockMotion(
    val eventId: Long,
    val roundKey: String,
    val sourceRoundIndex: Int?,
    val sourceTopicIndex: Int?,
    val rowsDown: Int,
)

/** Compare GET snapshots for the same stable node. Initial load never creates an event. */
internal fun detectLessonUnlock(
    before: LessonUiState, topics: List<TopicSectionUi>, currentKey: String?, eventId: Long,
): LessonUnlockMotion? {
    val old = before.topics.flatMapIndexed { index, topic -> topic.rounds.map { index to it } }
    val new = topics.flatMap { it.rounds }
    val targetIndex = new.indexOfFirst { it.key == currentKey }
    val target = new.getOrNull(targetIndex) ?: return null
    val previous = old.firstOrNull { it.second.key == target.key }?.second ?: return null
    if (previous.state != PathNodeState.Locked || target.state != PathNodeState.Current || target.roundId == null) return null
    val sourceIndex = old.indexOfFirst { it.second.key == before.currentRoundKey }
    val source = old.getOrNull(sourceIndex)
    return LessonUnlockMotion(eventId, target.key, source?.second?.index, source?.first,
        if (sourceIndex < 0) 0 else (targetIndex - sourceIndex).coerceIn(-1, 1))
}
