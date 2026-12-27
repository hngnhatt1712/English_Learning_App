package com.nhom21.english_learning_app.data.remote.api

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.PaginatedData
import com.nhom21.english_learning_app.data.remote.dto.FlashcardDto
import com.nhom21.english_learning_app.data.remote.dto.FlashcardLibraryItemDto
import com.nhom21.english_learning_app.data.remote.dto.FlashcardMemoryDto
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.core.network.RequestReplayPolicy
import com.nhom21.english_learning_app.data.remote.dto.FlashcardReviewRequest
import com.nhom21.english_learning_app.data.remote.dto.FlashcardReviewResultDto
import com.nhom21.english_learning_app.data.remote.dto.MemorySimulationDto
import com.nhom21.english_learning_app.data.remote.dto.MemorySimulationRequest
import com.nhom21.english_learning_app.data.remote.dto.VocabularyActionRequest
import com.nhom21.english_learning_app.data.remote.dto.VocabularyActionResultDto
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query
import retrofit2.http.Tag

interface VocabularyApi {
    @GET("vocabulary/quiz")
    suspend fun getVocabularyQuiz(
        @Query("topicId") topicId: String,
        @Query("count") count: Int = 10,
        @Tag session: SessionRequest? = null,
    ): Response<ApiResponse<com.nhom21.english_learning_app.data.remote.dto.VocabularyQuizDto>>

    @POST("vocabulary/quiz/submit")
    suspend fun submitVocabularyQuiz(
        @Body request: com.nhom21.english_learning_app.data.remote.dto.SubmitVocabularyQuizRequest,
        @Tag session: SessionRequest? = null,
        @Tag replayPolicy: RequestReplayPolicy = RequestReplayPolicy.NO_REPLAY,
    ): Response<ApiResponse<com.nhom21.english_learning_app.data.remote.dto.QuizResultDto>>

    @GET("flashcards")
    suspend fun getFlashcardLibrary(
        @Query("topicId") topicId: String? = null,
        @Query("search") search: String? = null,
        @Query("page") page: Int = 1,
        @Query("limit") limit: Int = 20,
        @Tag session: SessionRequest? = null,
    ): Response<ApiResponse<PaginatedData<FlashcardLibraryItemDto>>>

    @GET("flashcards/review")
    suspend fun getFlashcardReview(
        @Query("page") page: Int = 1,
        @Query("limit") limit: Int = 20,
        @Tag session: SessionRequest? = null,
    ): Response<ApiResponse<PaginatedData<FlashcardDto>>>

    @POST("flashcards/review")
    suspend fun submitFlashcardRating(
        @Body request: FlashcardReviewRequest,
        @Tag session: SessionRequest? = null,
        @Tag replayPolicy: RequestReplayPolicy = RequestReplayPolicy.NO_REPLAY,
    ): Response<ApiResponse<FlashcardReviewResultDto>>

    @GET("flashcards/{vocabularyId}/memory")
    suspend fun getFlashcardMemory(
        @Path("vocabularyId") vocabularyId: String,
        @Tag session: SessionRequest? = null,
    ): Response<ApiResponse<FlashcardMemoryDto>>

    @POST("flashcards/memory/simulate")
    suspend fun simulateMemory(
        @Body request: MemorySimulationRequest,
        @Tag session: SessionRequest? = null,
        @Tag replayPolicy: RequestReplayPolicy = RequestReplayPolicy.NO_REPLAY,
    ): Response<ApiResponse<MemorySimulationDto>>

    @POST("rounds/{roundId}/vocabulary-action")
    suspend fun vocabularyAction(
        @Path("roundId") roundId: String,
        @Body request: VocabularyActionRequest,
    ): Response<ApiResponse<VocabularyActionResultDto>>
}
