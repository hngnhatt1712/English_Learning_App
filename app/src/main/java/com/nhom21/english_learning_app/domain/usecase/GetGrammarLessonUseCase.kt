package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.domain.repository.GrammarRepository
import javax.inject.Inject

class GetGrammarLessonUseCase @Inject constructor(private val repository: GrammarRepository) {
    suspend operator fun invoke(session: SessionSnapshot, grammarLessonId: String) =
        repository.getGrammarLesson(session, grammarLessonId)
}
