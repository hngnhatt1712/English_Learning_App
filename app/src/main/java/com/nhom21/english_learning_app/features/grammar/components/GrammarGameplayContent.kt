package com.nhom21.english_learning_app.features.grammar.components

import com.nhom21.english_learning_app.domain.model.GrammarMode
import com.nhom21.english_learning_app.domain.model.GrammarQuestionSet
import com.nhom21.english_learning_app.domain.model.QuestionContent
import java.util.UUID

internal fun GrammarQuestionSet.isPlayableFor(lessonId: String, expectedMode: GrammarMode): Boolean =
    grammarLessonId == lessonId && mode == expectedMode &&
        totalQuestions == questions.size && questions.map { it.id }.distinct().size == questions.size &&
        questions.all { question ->
            val options = question.content.grammarOptions()
            question.id.isCanonicalUuid() && when {
                options != null -> options.isNotEmpty() &&
                    options.map { it.id }.distinct().size == options.size &&
                    options.all { it.id.isNotBlank() }
                else -> question.content is QuestionContent.FillBlank
            }
        }

private fun String.isCanonicalUuid(): Boolean =
    runCatching { UUID.fromString(this).toString().equals(this, ignoreCase = true) }.getOrDefault(false)
