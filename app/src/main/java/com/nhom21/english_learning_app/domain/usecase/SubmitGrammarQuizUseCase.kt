package com.nhom21.english_learning_app.domain.usecase

import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.domain.model.GrammarQuizSubmission
import com.nhom21.english_learning_app.domain.repository.GrammarRepository
import javax.inject.Inject

class SubmitGrammarQuizUseCase @Inject constructor(private val repository: GrammarRepository) {
    suspend operator fun invoke(session: SessionSnapshot, submission: GrammarQuizSubmission) =
        repository.submitGrammarQuiz(session, submission)
}
