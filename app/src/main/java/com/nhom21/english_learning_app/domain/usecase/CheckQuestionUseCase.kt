package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.VocabularyQuizRepository
import com.nhom21.english_learning_app.domain.model.Answer
import javax.inject.Inject

class CheckQuestionUseCase @Inject constructor(private val repository: VocabularyQuizRepository) {
    suspend operator fun invoke(session: SessionSnapshot, questionId: String, answer: Answer) =
        repository.check(session, questionId, answer)
}
