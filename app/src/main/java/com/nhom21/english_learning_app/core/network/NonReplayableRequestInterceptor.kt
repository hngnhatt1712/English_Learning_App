package com.nhom21.english_learning_app.core.network

import okhttp3.Interceptor
import okhttp3.RequestBody
import okhttp3.Response
import okio.BufferedSink

/** Local transport metadata only; never serialized as an HTTP header or JSON field. */
enum class RequestReplayPolicy { NO_REPLAY }

/** Protects mutations on the existing authenticated client, without a second client or Retrofit. */
class NonReplayableRequestInterceptor : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        val body = request.body
        if (request.tag(RequestReplayPolicy::class.java) != RequestReplayPolicy.NO_REPLAY || body == null) {
            return chain.proceed(request)
        }
        val oneShot = object : RequestBody() {
            override fun contentType() = body.contentType()
            override fun contentLength() = body.contentLength()
            override fun isOneShot() = true
            override fun writeTo(sink: BufferedSink) = body.writeTo(sink)
        }
        return chain.proceed(request.newBuilder().method(request.method, oneShot).build())
    }
}
