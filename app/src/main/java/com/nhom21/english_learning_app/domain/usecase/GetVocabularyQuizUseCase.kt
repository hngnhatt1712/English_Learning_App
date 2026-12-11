package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.VocabularyQuizRepository
import javax.inject.Inject

class GetVocabularyQuizUseCase @Inject constructor(private val repository: VocabularyQuizRepository) {
    suspend operator fun invoke(session: SessionSnapshot, topicId: String, count: Int) = repository.get(session, topicId, count)
}
