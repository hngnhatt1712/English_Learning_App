package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import javax.inject.Inject

class GetWordMemoryUseCase @Inject constructor(private val repository: FlashcardRepository) {
    suspend operator fun invoke(session: SessionSnapshot, vocabularyId: String) = repository.memory(session, vocabularyId)
}
