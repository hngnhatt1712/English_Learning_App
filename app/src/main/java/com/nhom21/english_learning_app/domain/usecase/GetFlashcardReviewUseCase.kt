package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import javax.inject.Inject

class GetFlashcardReviewUseCase @Inject constructor(private val repository: FlashcardRepository) {
    suspend operator fun invoke(session: SessionSnapshot, page: Int, limit: Int = 100) = repository.review(session, page, limit)
}
