package com.nhom21.english_learning_app.data.remote.api

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.data.remote.dto.ProgressDto
import retrofit2.Response
import retrofit2.http.GET
import retrofit2.http.Tag

interface ProgressApi {
    @GET("progress")
    suspend fun getProgress(@Tag session: SessionRequest? = null): Response<ApiResponse<ProgressDto>>
}
