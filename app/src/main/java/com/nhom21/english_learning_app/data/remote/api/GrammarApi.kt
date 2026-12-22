package com.nhom21.english_learning_app.data.remote.api

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.PaginatedData
import com.nhom21.english_learning_app.core.network.RequestReplayPolicy
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.data.remote.dto.*
import retrofit2.Response
import retrofit2.http.*

interface GrammarApi {
    @GET("grammar")
    suspend fun getGrammarList(
        @Query("levelId") levelId: String? = null,
        @Query("page") page: Int = 1,
        @Query("limit") limit: Int = 20,
        @Tag session: SessionRequest? = null,
    ): Response<ApiResponse<PaginatedData<GrammarLessonSummaryDto>>>

    @GET("grammar/{grammarLessonId}")
    suspend fun getGrammarLesson(
        @Path("grammarLessonId") grammarLessonId: String,
        @Tag session: SessionRequest? = null,
    ): Response<ApiResponse<GrammarLessonDetailDto>>

    @GET("grammar/{grammarLessonId}/quiz")
    suspend fun getGrammarQuiz(
        @Path("grammarLessonId") grammarLessonId: String,
        @Query("mode") mode: GrammarModeDto = GrammarModeDto.QUIZ,
        @Tag session: SessionRequest? = null,
    ): Response<ApiResponse<GrammarQuizDto>>

    @POST("grammar/quiz/submit")
    suspend fun submitGrammarQuiz(
        @Body request: SubmitGrammarQuizRequest,
        @Tag session: SessionRequest? = null,
        @Tag replayPolicy: RequestReplayPolicy = RequestReplayPolicy.NO_REPLAY,
    ): Response<ApiResponse<QuizResultDto>>
}
