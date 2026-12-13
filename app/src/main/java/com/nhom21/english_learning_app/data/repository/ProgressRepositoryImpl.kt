package com.nhom21.english_learning_app.data.repository

import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.callApi
import com.nhom21.english_learning_app.data.remote.api.ProgressApi
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.domain.repository.ProgressRepository
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class ProgressRepositoryImpl @Inject constructor(
    private val api: ProgressApi,
    private val errors: ApiErrorParser,
) : ProgressRepository {
    override suspend fun getProgress(session: SessionSnapshot) =
        errors.callApi({ api.getProgress(SessionRequest(session)) }) { it.toDomain() }
}
