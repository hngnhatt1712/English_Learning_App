package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import javax.inject.Inject

class SubmitFlashcardRatingUseCase @Inject constructor(private val repository: FlashcardRepository) {
    suspend operator fun invoke(session: SessionSnapshot, id: String, rating: FlashcardRating) = repository.rate(session, id, rating)
}
