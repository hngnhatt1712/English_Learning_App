package com.nhom21.english_learning_app.domain.repository

import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.domain.model.Progress

interface ProgressRepository {
    suspend fun getProgress(session: SessionSnapshot): ApiResult<Progress>
}
