package com.nhom21.english_learning_app.features.grammar.components

import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.TextOption

/** A caller-owned draft, including the identity of the question that produced it. */
internal data class GrammarAnswerDraft(val questionId: String, val answer: Answer? = null) {
    fun answerFor(question: Question): Answer? =
        answer?.takeIf { question.id == questionId && question.content.acceptsGrammarAnswer(it) }

    /** UI readiness only. Keep unanswered and explicit empty text distinct in the draft. */
    fun answerForCheck(question: Question): Answer? = answerFor(question)?.takeUnless {
        it is Answer.FillBlank && (it.text.isBlank() || it.text.codePointCount(0, it.text.length) > 100)
    }
}

internal fun QuestionContent.grammarOptions(): List<TextOption>? = when (this) {
    is QuestionContent.MultipleChoice -> options
    is QuestionContent.SentenceCorrection -> options
    is QuestionContent.SentenceCompletion -> options
    else -> null
}

internal fun QuestionContent.grammarOptionAnswer(optionId: String): Answer? = when (this) {
    is QuestionContent.MultipleChoice -> Answer.MultipleChoice(optionId)
    is QuestionContent.SentenceCorrection -> Answer.SentenceCorrection(optionId)
    is QuestionContent.SentenceCompletion -> Answer.SentenceCompletion(optionId)
    else -> null
}

internal fun Answer.grammarOptionId(): String? = when (this) {
    is Answer.MultipleChoice -> optionId
    is Answer.SentenceCorrection -> optionId
    is Answer.SentenceCompletion -> optionId
    else -> null
}

private fun QuestionContent.acceptsGrammarAnswer(answer: Answer): Boolean {
    if (this is QuestionContent.FillBlank) return answer is Answer.FillBlank
    val id = answer.grammarOptionId() ?: return false
    return grammarOptionAnswer(id) == answer && grammarOptions()?.any { it.id == id } == true
}

/** Resolve only the ID or text supplied by the backend in its result. */
internal fun Question.grammarFeedbackAnswer(result: com.nhom21.english_learning_app.domain.model.QuestionResult): String? =
    grammarAnswerText(GrammarAnswerDraft(result.questionId, result.correctAnswer))

internal fun Question.grammarAnswerText(draft: GrammarAnswerDraft): String? {
    val answer = draft.answerFor(this) ?: return null
    if (answer is Answer.FillBlank) return answer.text
    return content.grammarOptions()?.firstOrNull { it.id == answer.grammarOptionId() }?.text
}
