package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.domain.repository.GrammarRepository
import javax.inject.Inject

class GetGrammarListUseCase @Inject constructor(private val repository: GrammarRepository) {
    suspend operator fun invoke(session: SessionSnapshot, levelId: String? = null, page: Int = 1, limit: Int = 20) =
        repository.getGrammarList(session, levelId, page, limit)
}
