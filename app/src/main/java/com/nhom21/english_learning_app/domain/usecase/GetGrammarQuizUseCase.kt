package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.domain.model.GrammarMode
import com.nhom21.english_learning_app.domain.repository.GrammarRepository
import javax.inject.Inject

class GetGrammarQuizUseCase @Inject constructor(private val repository: GrammarRepository) {
    suspend operator fun invoke(session: SessionSnapshot, grammarLessonId: String, mode: GrammarMode = GrammarMode.QUIZ) =
        repository.getGrammarQuiz(session, grammarLessonId, mode)
}
