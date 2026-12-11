package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.VocabularyQuizRepository
import com.nhom21.english_learning_app.domain.model.QuizAnswer
import javax.inject.Inject

class SubmitVocabularyQuizUseCase @Inject constructor(private val repository: VocabularyQuizRepository) {
    suspend operator fun invoke(session: SessionSnapshot, topicId: String, answers: List<QuizAnswer>) =
        repository.submit(session, topicId, answers)
}
