package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.RoundType

internal data class RepairItemId(val questionId: String, val leftId: String? = null)
internal data class RepairProgress(val repairedCount: Int, val total: Int, val stars: Int)
internal sealed interface RoundRepairUiState : RoundUiState {
    data object InvalidContent : RoundRepairUiState
}

/** One retained main result and one repair session for all supported question types. */
internal data class RoundRepairSession(
    val result: RoundResult,
    val resultId: Long,
    val type: RoundType,
    val questions: List<Question>,
    val items: Set<RepairItemId>,
    val repaired: Set<RepairItemId> = emptySet(),
    val resumeState: RoundUiState? = null,
    val invalidContent: Boolean = false,
) {
    val progress get() = RepairProgress(repaired.size, items.size, result.bestStars)

    fun resolved(questionId: String, leftId: String? = null): RoundRepairSession {
        val key = RepairItemId(questionId, leftId)
        return if (key in items) copy(repaired = repaired + key) else this
    }
}

/** Map only server feedback. Unknown references fail instead of dropping a repair item. */
internal fun buildRepairSession(
    result: RoundResult, resultId: Long, type: RoundType, questions: List<Question>,
): RoundRepairSession {
    val byId = questions.associateBy { it.id }
    val failed = linkedSetOf<RepairItemId>()
    result.results.forEach { feedback ->
        val question = requireNotNull(byId[feedback.questionId]) { "Unknown repair question" }
        val content = question.content
        if (content is QuestionContent.Matching) {
            require(feedback.correctAnswer == null && feedback.explanation == null) { "Invalid matching feedback shape" }
            val leftIds = content.left.map { it.id }.toSet()
            val pairs = requireNotNull(feedback.pairResults) { "Missing matching feedback" }
            pairs.forEach {
                require(it.leftId in leftIds) { "Unknown repair matching item" }
                if (!it.isCorrect) failed += RepairItemId(question.id, it.leftId)
            }
            require(pairs.map { it.leftId }.toSet() == leftIds) { "Incomplete matching feedback" }
            require(feedback.isCorrect == pairs.all { it.isCorrect }) { "Inconsistent matching feedback" }
        } else if (!feedback.isCorrect) {
            require(content is QuestionContent.MultipleChoice || content is QuestionContent.PictureChoice ||
                content is QuestionContent.FillBlank || content is QuestionContent.Translate ||
                content is QuestionContent.SentenceOrder) { "Unsupported repair question" }
            failed += RepairItemId(question.id)
        }
    }
    val targets = questions.sortedBy { it.order }.mapNotNull { question ->
        val keys = failed.filter { it.questionId == question.id }
        if (keys.isEmpty()) return@mapNotNull null
        val content = question.content
        if (content is QuestionContent.Matching) {
            val ids = keys.map { it.leftId }.toSet()
            question.copy(content = content.copy(left = content.left.filter { it.id in ids }))
        } else question
    }
    return RoundRepairSession(result, resultId, type, targets, failed)
}
