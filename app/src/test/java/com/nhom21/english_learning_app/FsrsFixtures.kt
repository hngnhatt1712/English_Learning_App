package com.nhom21.english_learning_app

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.NetworkModule
import kotlinx.serialization.json.Json

/** Real backend responses in `src/test/resources/fsrs`, decoded with the app's own [Json]. */
internal object FsrsFixtures {
    val json: Json = NetworkModule.provideJson()

    fun read(name: String): String =
        requireNotNull(javaClass.getResource("/fsrs/$name.json")) { "Missing fixture $name" }.readText(Charsets.UTF_8)

    inline fun <reified T> data(name: String): T {
        val envelope = json.decodeFromString<ApiResponse<T>>(read(name))
        check(envelope.status && envelope.error == null) { "$name is not a success envelope" }
        return requireNotNull(envelope.data)
    }
}
