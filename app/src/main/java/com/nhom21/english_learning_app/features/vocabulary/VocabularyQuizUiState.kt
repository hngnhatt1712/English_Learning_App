package com.nhom21.english_learning_app.features.vocabulary

import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.domain.model.*

internal enum class QuizPhase { SETUP, PLAYING, SUBMITTING, SUBMIT_FAILED, RESULT }
internal data class QuizTopic(val topic: Topic, val levelName: String)
internal data class VocabularyQuizUiState(
    val ownerGeneration: String? = null,
    val phase: QuizPhase = QuizPhase.SETUP,
    val topics: List<QuizTopic> = emptyList(),
    val selectedTopicId: String? = null,
    val count: Int = 10,
    val loadingTopics: Boolean = false,
    val starting: Boolean = false,
    val error: ApiFailure? = null,
    val invalidContent: Boolean = false,
    val questions: List<Question> = emptyList(),
    val index: Int = 0,
    val optionId: String? = null,
    val tokenIds: List<String> = emptyList(),
    val draft: String = "",
    val keyboard: Boolean = false,
    val checking: Boolean = false,
    val feedback: QuestionResult? = null,
    val answers: List<QuizAnswer> = emptyList(),
    val result: QuizResult? = null,
) {
    val question get() = questions.getOrNull(index)
    val editable get() = phase == QuizPhase.PLAYING && !checking && feedback == null
    val canStart get() = !loadingTopics && !starting && topics.any { it.topic.id == selectedTopicId }
    fun answer(): Answer? = when (val content = question?.content) {
        is QuestionContent.MultipleChoice -> optionId?.takeIf { id -> content.options.any { it.id == id } }?.let(Answer::MultipleChoice)
        is QuestionContent.PictureChoice -> optionId?.takeIf { id -> content.options.any { it.id == id } }?.let(Answer::PictureChoice)
        is QuestionContent.FillBlank -> {
            val text = if (content.wordBank == null) draft else tokenIds.singleOrNull()?.toIntOrNull()?.let { content.wordBank.getOrNull(it) }
            text?.takeIf { it.isNotBlank() && it.length <= 100 }?.let(Answer::FillBlank)
        }
        is QuestionContent.Translate -> if (keyboard) draft.takeIf { it.isNotBlank() }?.let(Answer::TranslateText)
            else tokenIds.takeIf { it.isNotEmpty() }?.let { Answer.Translate(it.toList()) }
        else -> null
    }
}

/** Validate public content; never infer answers, scores, or unlocks. */
internal fun Question.supportedQuizContent(): Boolean = id.isNotBlank() && when (val c = content) {
    is QuestionContent.MultipleChoice -> c.options.isNotEmpty() && c.options.all { it.id.isNotBlank() && it.text.isNotBlank() } && c.options.map { it.id }.distinct().size == c.options.size
    is QuestionContent.PictureChoice -> c.options.isNotEmpty() && c.options.all { it.id.isNotBlank() && it.imageUrl.isNotBlank() } && c.options.map { it.id }.distinct().size == c.options.size
    is QuestionContent.FillBlank -> c.sentence.contains("___") && (c.wordBank == null || c.wordBank.isNotEmpty() && c.wordBank.all { it.isNotBlank() && it.length <= 100 })
    is QuestionContent.Translate -> c.sourceText.isNotBlank() && c.direction != TranslationDirection.UNKNOWN && c.tokens.isNotEmpty() && c.tokens.all { it.id.isNotBlank() && it.text.isNotBlank() } && c.tokens.map { it.id }.distinct().size == c.tokens.size
    else -> false
}

internal fun Question.acceptsQuizFeedback(result: QuestionResult): Boolean {
    if (result.questionId != id || result.pairResults != null) return false
    val answer = result.correctAnswer
    return when (val c = content) {
        is QuestionContent.MultipleChoice -> answer is Answer.MultipleChoice && c.options.any { it.id == answer.optionId }
        is QuestionContent.PictureChoice -> answer is Answer.PictureChoice && c.options.any { it.id == answer.optionId }
        is QuestionContent.FillBlank -> answer is Answer.FillBlank
        is QuestionContent.Translate -> answer is Answer.Translate && answer.tokenIds.isNotEmpty() &&
            answer.tokenIds.distinct().size == answer.tokenIds.size && answer.tokenIds.all { id -> c.tokens.any { it.id == id } }
        else -> false
    }
}

internal fun Question.quizCorrectAnswerText(answer: Answer?): String? {
    return when (val c = content) {
    is QuestionContent.MultipleChoice -> (answer as? Answer.MultipleChoice)?.let { correct -> c.options.find { it.id == correct.optionId }?.text }
    is QuestionContent.FillBlank -> (answer as? Answer.FillBlank)?.text
    is QuestionContent.Translate -> (answer as? Answer.Translate)?.tokenIds?.map { id -> c.tokens.find { it.id == id }?.text ?: return null }?.joinToString(" ")
    else -> null
    }
}
