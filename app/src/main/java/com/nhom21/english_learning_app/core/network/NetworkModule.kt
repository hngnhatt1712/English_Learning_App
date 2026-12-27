package com.nhom21.english_learning_app.core.network

import com.nhom21.english_learning_app.BuildConfig
import com.nhom21.english_learning_app.data.remote.api.AuthApi
import com.nhom21.english_learning_app.data.remote.api.HomeApi
import com.nhom21.english_learning_app.data.remote.api.LevelApi
import com.nhom21.english_learning_app.data.remote.api.ProfileApi
import com.nhom21.english_learning_app.data.remote.api.QuestionApi
import com.nhom21.english_learning_app.data.remote.api.RoundApi
import com.nhom21.english_learning_app.data.remote.api.TopicApi
import com.nhom21.english_learning_app.data.remote.api.VocabularyApi
import com.nhom21.english_learning_app.data.remote.dto.QuestionDto
import com.nhom21.english_learning_app.data.remote.dto.unknownQuestionDeserializer
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import kotlinx.serialization.json.Json
import kotlinx.serialization.modules.SerializersModule
import okhttp3.ConnectionPool
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.util.concurrent.TimeUnit
import javax.inject.Singleton

/**
 * Hilt module configuring networking components (Json, OkHttp, Retrofit, AuthApi)
 * per decisions D-A2, D-A9, and D-A10.
 */
@Module
@InstallIn(SingletonComponent::class)
object NetworkModule {
    @Provides
    @Singleton
    fun provideProgressApi(retrofit: Retrofit): com.nhom21.english_learning_app.data.remote.api.ProgressApi =
        retrofit.create(com.nhom21.english_learning_app.data.remote.api.ProgressApi::class.java)

    @Provides
    @Singleton
    fun provideGrammarApi(retrofit: Retrofit): com.nhom21.english_learning_app.data.remote.api.GrammarApi =
        retrofit.create(com.nhom21.english_learning_app.data.remote.api.GrammarApi::class.java)

    @Provides
    @Singleton
    fun provideNotificationsApi(retrofit: Retrofit): com.nhom21.english_learning_app.data.remote.api.NotificationsApi =
        retrofit.create(com.nhom21.english_learning_app.data.remote.api.NotificationsApi::class.java)

    @Provides
    @Singleton
    fun provideJson(): Json = Json {
        ignoreUnknownKeys = true
        explicitNulls = true
        encodeDefaults = false
        coerceInputValues = true
        classDiscriminator = "type"
        serializersModule = SerializersModule {
            polymorphicDefaultDeserializer(QuestionDto::class) { type ->
                type?.let(::unknownQuestionDeserializer)
            }
        }
    }

    @Provides
    @Singleton
    fun provideHttpLoggingInterceptor(): HttpLoggingInterceptor {
        return HttpLoggingInterceptor().apply {
            level = if (BuildConfig.DEBUG) {
                HttpLoggingInterceptor.Level.BASIC
            } else {
                HttpLoggingInterceptor.Level.NONE
            }
            redactHeader("Authorization")
        }
    }

    @Provides
    @Singleton
    fun provideOkHttpClient(
        authInterceptor: AuthInterceptor,
        loggingInterceptor: HttpLoggingInterceptor
    ): OkHttpClient {
        return OkHttpClient.Builder()
            // Evict idle sockets before Uvicorn's default 5 s cutoff, including on unconfigured dev servers.
            .connectionPool(ConnectionPool(5, 3, TimeUnit.SECONDS))
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(30, TimeUnit.SECONDS)
            .addInterceptor(authInterceptor)
            .addInterceptor(NonReplayableRequestInterceptor())
            .addInterceptor(loggingInterceptor)
            .build()
    }

    @Provides
    @Singleton
    fun provideRetrofit(
        okHttpClient: OkHttpClient,
        json: Json
    ): Retrofit {
        val contentType = "application/json".toMediaType()
        return Retrofit.Builder()
            .baseUrl(BuildConfig.BASE_URL)
            .client(okHttpClient)
            .addConverterFactory(json.asConverterFactory(contentType))
            .build()
    }

    @Provides
    @Singleton
    fun provideAuthApi(retrofit: Retrofit): AuthApi {
        return retrofit.create(AuthApi::class.java)
    }

    @Provides
    @Singleton
    fun provideHomeApi(retrofit: Retrofit): HomeApi {
        return retrofit.create(HomeApi::class.java)
    }

    @Provides
    @Singleton
    fun provideLevelApi(retrofit: Retrofit): LevelApi {
        return retrofit.create(LevelApi::class.java)
    }

    @Provides
    @Singleton
    fun provideProfileApi(retrofit: Retrofit): ProfileApi {
        return retrofit.create(ProfileApi::class.java)
    }

    @Provides
    @Singleton
    fun provideTopicApi(retrofit: Retrofit): TopicApi {
        return retrofit.create(TopicApi::class.java)
    }

    @Provides
    @Singleton
    fun provideRoundApi(retrofit: Retrofit): RoundApi = retrofit.create(RoundApi::class.java)

    @Provides
    @Singleton
    fun provideVocabularyApi(retrofit: Retrofit): VocabularyApi = retrofit.create(VocabularyApi::class.java)

    @Provides
    @Singleton
    fun provideQuestionApi(retrofit: Retrofit): QuestionApi = retrofit.create(QuestionApi::class.java)
}
