package com.nhom21.english_learning_app.data.remote.api

import com.nhom21.english_learning_app.core.network.SessionRequest
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.POST
import retrofit2.http.Tag

@Serializable
class DeviceTokenRequest(val fcmToken: String, val platform: String) {
    override fun toString() = "DeviceTokenRequest(redacted)"
}

interface NotificationsApi {
    @POST("notifications/device-token")
    suspend fun registerDeviceToken(
        @Body request: DeviceTokenRequest,
        @Tag session: SessionRequest
    ): Response<JsonObject>
}
