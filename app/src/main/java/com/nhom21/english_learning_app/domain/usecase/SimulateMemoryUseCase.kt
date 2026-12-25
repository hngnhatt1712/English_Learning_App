package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import javax.inject.Inject

class SimulateMemoryUseCase @Inject constructor(private val repository: FlashcardRepository) {
    suspend operator fun invoke(session: SessionSnapshot, input: MemorySimulationInput) = repository.simulate(session, input)
}
