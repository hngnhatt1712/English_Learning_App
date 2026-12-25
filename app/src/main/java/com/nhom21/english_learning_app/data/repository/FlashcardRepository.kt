package com.nhom21.english_learning_app.data.repository

import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.callApi
import com.nhom21.english_learning_app.data.remote.api.VocabularyApi
import com.nhom21.english_learning_app.data.remote.dto.FlashcardReviewRequest
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.data.remote.mapper.toDto
import com.nhom21.english_learning_app.domain.model.*
import javax.inject.Inject
import javax.inject.Singleton

interface FlashcardRepository {
    suspend fun library(session: SessionSnapshot, topicId: String?, search: String?, page: Int, limit: Int = 20): ApiResult<FlashcardPage<FlashcardWord>>
    suspend fun review(session: SessionSnapshot, page: Int, limit: Int = 100): ApiResult<FlashcardPage<ReviewFlashcard>>
    suspend fun rate(session: SessionSnapshot, id: String, rating: FlashcardRating): ApiResult<FlashcardRatingReceipt>

    /** Not cached: every rating makes the previous answer outdated. */
    suspend fun memory(session: SessionSnapshot, vocabularyId: String): ApiResult<WordMemory>

    /** Reads and writes no learning progress. */
    suspend fun simulate(session: SessionSnapshot, input: MemorySimulationInput): ApiResult<MemorySimulation>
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
        errors.callApi({ api.submitFlashcardRating(FlashcardReviewRequest(id, rating.toDto()), SessionRequest(session)) }) {
            it.toDomain()
        }

    override suspend fun memory(session: SessionSnapshot, vocabularyId: String) =
        errors.callApi({ api.getFlashcardMemory(vocabularyId, SessionRequest(session)) }) { it.toDomain() }

    override suspend fun simulate(session: SessionSnapshot, input: MemorySimulationInput) =
        errors.callApi({ api.simulateMemory(input.toDto(), SessionRequest(session)) }) { it.toDomain() }
}
