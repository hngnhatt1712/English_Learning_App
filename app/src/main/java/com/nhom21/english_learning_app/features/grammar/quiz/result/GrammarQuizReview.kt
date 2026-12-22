package com.nhom21.english_learning_app.features.grammar.quiz.result

import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuizAnswer
import com.nhom21.english_learning_app.domain.model.QuizResult
import com.nhom21.english_learning_app.features.grammar.components.GrammarAnswerDraft
import com.nhom21.english_learning_app.features.grammar.components.grammarAnswerText
import com.nhom21.english_learning_app.features.grammar.components.grammarFeedbackAnswer

internal enum class GrammarReviewStatus { Correct, Incorrect, Unanswered }

internal data class GrammarReviewItem(
    val question: Question,
    val number: Int,
    val status: GrammarReviewStatus,
    val submittedAnswer: String?,
    val correctAnswer: String?,
    val explanation: String?,
)

internal fun grammarQuizReview(
    questions: List<Question>,
    answers: List<QuizAnswer>,
    result: QuizResult,
): List<GrammarReviewItem> {
    val submitted = answers.associateBy { it.questionId }
    val graded = result.results.associateBy { it.questionId }
    return questions.mapIndexedNotNull { index, question ->
        val feedback = graded[question.id] ?: return@mapIndexedNotNull null
        val answer = submitted[question.id]
        GrammarReviewItem(
            question = question,
            number = index + 1,
            status = when {
                answer == null -> GrammarReviewStatus.Unanswered
                feedback.isCorrect -> GrammarReviewStatus.Correct
                else -> GrammarReviewStatus.Incorrect
            },
            submittedAnswer = answer?.let {
                question.grammarAnswerText(GrammarAnswerDraft(it.questionId, it.answer))
            },
            correctAnswer = question.grammarFeedbackAnswer(feedback),
            explanation = feedback.explanation?.takeIf { it.isNotBlank() },
        )
    }
}
