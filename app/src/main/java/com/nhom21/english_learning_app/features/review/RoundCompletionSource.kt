package com.nhom21.english_learning_app.features.review

import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.data.repository.ProfileRepository
import com.nhom21.english_learning_app.domain.model.Level
import com.nhom21.english_learning_app.domain.model.LessonDetail
import com.nhom21.english_learning_app.domain.model.Profile
import com.nhom21.english_learning_app.domain.model.Topic
import com.nhom21.english_learning_app.domain.model.TopicDetail
import com.nhom21.english_learning_app.domain.usecase.GetLessonUseCase
import com.nhom21.english_learning_app.domain.usecase.GetLevelsUseCase
import com.nhom21.english_learning_app.domain.usecase.GetTopicDetailUseCase
import com.nhom21.english_learning_app.domain.usecase.GetTopicsUseCase
import javax.inject.Inject

interface RoundCompletionSource {
    suspend fun lesson(id: String): ApiResult<LessonDetail>
    suspend fun topic(id: String): ApiResult<TopicDetail>
    suspend fun levels(): ApiResult<List<Level>>
    suspend fun topics(levelId: String): ApiResult<List<Topic>>
    suspend fun selectLevel(id: String): ApiResult<Profile>
}

/** Existing repositories perform authenticated GETs, without using Lesson's pre-submit UI cache. */
class RepositoryRoundCompletionSource @Inject constructor(
    private val getLesson: GetLessonUseCase,
    private val getTopic: GetTopicDetailUseCase,
    private val getLevels: GetLevelsUseCase,
    private val getTopics: GetTopicsUseCase,
    private val profile: ProfileRepository,
) : RoundCompletionSource {
    override suspend fun lesson(id: String) = getLesson(id)
    override suspend fun topic(id: String) = getTopic(id)
    override suspend fun levels() = getLevels()
    override suspend fun topics(levelId: String) = getTopics(levelId)
    override suspend fun selectLevel(id: String) = profile.selectLevel(id)
}
