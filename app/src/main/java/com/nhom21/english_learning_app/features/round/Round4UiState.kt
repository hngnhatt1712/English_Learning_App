package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.TextOption

/** Legacy instruction prompts are not translations; never synthesize missing meaning text. */
internal fun com.nhom21.english_learning_app.domain.model.Question.applicationMeaning(): String? =
    when (content) {
        is QuestionContent.FillBlank, is QuestionContent.SentenceOrder -> prompt.trim().takeIf {
            it.isNotEmpty() && it != "Complete the sentence." && it != "Put the words in order."
        }
        else -> null
    }

internal sealed interface Round4UiState : RoundUiState {
    data object Loading : Round4UiState
    data object Exited : Round4UiState
    data class RepairIntro(val total: Int) : Round4UiState
    data class Message(val reason: RoundMessage) : Round4UiState
    data class Submitting(val error: ApiErrorType? = null) : Round4UiState
    data class Completed(
        val result: RoundResult, val resultId: Long, val repairedCount: Int = 0, val repairTotal: Int = 0,
    ) : Round4UiState

    data class Question(
        val question: com.nhom21.english_learning_app.domain.model.Question,
        val number: Int,
        val total: Int,
        val keyboard: Boolean = question.content is QuestionContent.FillBlank && question.content.wordBank.isNullOrEmpty(),
        val draft: String = "",
        val selectedIds: List<String> = emptyList(),
        val checking: Boolean = false,
        val feedback: QuestionResult? = null,
        val error: ApiErrorType? = null,
        val repair: RepairProgress? = null,
        val runStars: Int = 0,
        val answered: Int = number - 1,
    ) : Round4UiState {
        val tokens: List<TextOption> get() = when (val content = question.content) {
            is QuestionContent.FillBlank -> content.wordBank.orEmpty().mapIndexed { index, word ->
                TextOption(index.toString(), word)
            }
            is QuestionContent.Translate -> content.tokens
            is QuestionContent.SentenceOrder -> content.tokens
            else -> emptyList()
        }

        /** Resolve only the answer IDs returned by the server, including feedback for typed translations. */
        fun correctAnswerText(): String? {
            val correct = feedback?.correctAnswer ?: return null
            val ids = when {
                question.content is QuestionContent.FillBlank && correct is Answer.FillBlank -> return correct.text
                question.content is QuestionContent.Translate && correct is Answer.Translate -> correct.tokenIds
                question.content is QuestionContent.SentenceOrder && correct is Answer.SentenceOrder -> correct.tokenIds
                else -> return null
            }
            val byId = tokens.associateBy { it.id }
            return ids.map { byId[it]?.text ?: return null }.joinToString(" ")
        }

        /** Validate feedback shape without comparing the learner's answer or deciding correctness. */
        fun acceptsRepairFeedback(result: QuestionResult): Boolean {
            if (result.questionId != question.id || result.pairResults != null) return false
            val correct = result.correctAnswer
            val ids = when (question.content) {
                is QuestionContent.FillBlank -> return correct is Answer.FillBlank
                is QuestionContent.Translate -> (correct as? Answer.Translate)?.tokenIds ?: return false
                is QuestionContent.SentenceOrder -> (correct as? Answer.SentenceOrder)?.tokenIds ?: return false
                else -> return false
            }
            val tokenIds = tokens.map { it.id }.toSet()
            if (ids.isEmpty() || ids.distinct().size != ids.size || ids.any { it !in tokenIds }) return false
            return question.content !is QuestionContent.SentenceOrder || ids.toSet() == tokenIds
        }

        fun answer(): Answer? = when (question.content) {
            is QuestionContent.FillBlank -> {
                val text = if (keyboard) draft.trim() else tokens.find { it.id == selectedIds.singleOrNull() }?.text
                text?.takeIf { it.isNotBlank() }?.let { Answer.FillBlank(it) }
            }
            is QuestionContent.Translate -> if (keyboard) {
                draft.trim().takeIf { it.isNotBlank() }?.let { Answer.TranslateText(it) }
            } else {
                selectedIds.takeIf { it.isNotEmpty() }?.let { Answer.Translate(it) }
            }
            is QuestionContent.SentenceOrder -> selectedIds
                .takeIf { it.isNotEmpty() && it.size == tokens.size }
                ?.let { Answer.SentenceOrder(it) }
            else -> null
        }
    }
}
