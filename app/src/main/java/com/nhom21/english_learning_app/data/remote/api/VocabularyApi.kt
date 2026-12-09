package com.nhom21.english_learning_app.data.remote.api

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.PaginatedData
import com.nhom21.english_learning_app.data.remote.dto.FlashcardDto
import com.nhom21.english_learning_app.data.remote.dto.FlashcardReviewRequest
import com.nhom21.english_learning_app.data.remote.dto.FlashcardReviewResultDto
import com.nhom21.english_learning_app.data.remote.dto.VocabularyActionRequest
import com.nhom21.english_learning_app.data.remote.dto.VocabularyActionResultDto
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

interface VocabularyApi {
    @GET("flashcards/review")
    suspend fun getFlashcardReview(
        @Query("page") page: Int = 1,
        @Query("limit") limit: Int = 20,
    ): Response<ApiResponse<PaginatedData<FlashcardDto>>>

    @POST("flashcards/review")
    suspend fun submitFlashcardRating(
        @Body request: FlashcardReviewRequest,
    ): Response<ApiResponse<FlashcardReviewResultDto>>

    @POST("rounds/{roundId}/vocabulary-action")
    suspend fun vocabularyAction(
        @Path("roundId") roundId: String,
        @Body request: VocabularyActionRequest,
    ): Response<ApiResponse<VocabularyActionResultDto>>
}
