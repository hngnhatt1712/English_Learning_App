package com.nhom21.english_learning_app.data.remote.api

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.data.remote.dto.NotificationSettingsDto
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Tag

@Serializable
class DeviceTokenRequest(val fcmToken: String, val platform: String) {
    override fun toString() = "DeviceTokenRequest(redacted)"
}

interface NotificationsApi {
    @GET("notifications/settings")
    suspend fun getSettings(@Tag session: SessionRequest): ApiResponse<NotificationSettingsDto>

    @PUT("notifications/settings")
    suspend fun updateSettings(
        @Body settings: NotificationSettingsDto,
        @Tag session: SessionRequest,
    ): ApiResponse<NotificationSettingsDto>

    @POST("notifications/device-token")
    suspend fun registerDeviceToken(
        @Body request: DeviceTokenRequest,
        @Tag session: SessionRequest
    ): Response<JsonObject>
}
