package com.nhom21.english_learning_app.data.repository

import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.callApi
import com.nhom21.english_learning_app.data.remote.api.VocabularyApi
import com.nhom21.english_learning_app.data.remote.dto.FlashcardReviewRequest
import com.nhom21.english_learning_app.data.remote.dto.SrsRatingDto
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.domain.model.*
import javax.inject.Inject
import javax.inject.Singleton

interface FlashcardRepository {
    suspend fun library(session: SessionSnapshot, topicId: String?, search: String?, page: Int, limit: Int = 20): ApiResult<FlashcardPage<FlashcardWord>>
    suspend fun review(session: SessionSnapshot, page: Int, limit: Int = 100): ApiResult<FlashcardPage<ReviewFlashcard>>
    suspend fun rate(session: SessionSnapshot, id: String, rating: FlashcardRating): ApiResult<FlashcardRatingReceipt>
}

@Singleton
class FlashcardRepositoryImpl @Inject constructor(
    private val api: VocabularyApi,
    private val errors: ApiErrorParser,
) : FlashcardRepository {
    override suspend fun library(session: SessionSnapshot, topicId: String?, search: String?, page: Int, limit: Int) =
        errors.callApi({ api.getFlashcardLibrary(topicId, search, page, limit, SessionRequest(session)) }) { data ->
            FlashcardPage(data.items.map { it.toDomain() }, data.total, data.page, data.limit, data.totalPages)
        }

    override suspend fun review(session: SessionSnapshot, page: Int, limit: Int) =
        errors.callApi({ api.getFlashcardReview(page, limit, SessionRequest(session)) }) { data ->
            FlashcardPage(data.items.map { it.toDomain() },
                data.total, data.page, data.limit, data.totalPages)
        }

    override suspend fun rate(session: SessionSnapshot, id: String, rating: FlashcardRating) =
        errors.callApi({ api.submitFlashcardRating(FlashcardReviewRequest(id, when (rating) {
            FlashcardRating.AGAIN -> SrsRatingDto.AGAIN
            FlashcardRating.HARD -> SrsRatingDto.HARD
            FlashcardRating.GOOD -> SrsRatingDto.GOOD
            FlashcardRating.EASY -> SrsRatingDto.EASY
        }), SessionRequest(session)) }) {
            it.toDomain()
        }
}
