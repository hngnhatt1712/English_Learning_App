package com.nhom21.english_learning_app.features.grammar.lesson

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.domain.model.GrammarLessonDetail

internal enum class GrammarLessonStep {
    EXPLANATION,
    EXAMPLE,
    PRACTICE,
}

internal data class GrammarLessonUiState(
    val lessonId: String,
    val content: GrammarLessonContent = GrammarLessonContent.Loading,
)

internal sealed interface GrammarLessonContent {
    data object Loading : GrammarLessonContent
    data class Error(val type: ApiErrorType) : GrammarLessonContent
    data class Ready(
        val lesson: GrammarLessonDetail,
        val step: GrammarLessonStep = GrammarLessonStep.EXPLANATION,
    ) : GrammarLessonContent {
        fun canStartPractice(destinationAvailable: Boolean): Boolean =
            step == GrammarLessonStep.PRACTICE && destinationAvailable && lesson.practiceQuestionCount > 0
    }
}
