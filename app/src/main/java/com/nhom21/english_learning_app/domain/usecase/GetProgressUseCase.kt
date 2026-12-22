package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.domain.repository.ProgressRepository
import javax.inject.Inject

class GetProgressUseCase @Inject constructor(private val repository: ProgressRepository) {
    suspend operator fun invoke(session: SessionSnapshot) = repository.getProgress(session)
}
