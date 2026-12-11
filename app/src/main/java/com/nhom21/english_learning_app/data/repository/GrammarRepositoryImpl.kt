package com.nhom21.english_learning_app.data.repository

import com.nhom21.english_learning_app.core.network.*
import com.nhom21.english_learning_app.data.remote.api.GrammarApi
import com.nhom21.english_learning_app.data.remote.dto.QuizKindDto
import com.nhom21.english_learning_app.data.remote.mapper.*
import com.nhom21.english_learning_app.domain.model.*
import com.nhom21.english_learning_app.domain.repository.GrammarRepository
import kotlinx.serialization.SerializationException
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class GrammarRepositoryImpl @Inject constructor(
    private val api: GrammarApi,
    private val errors: ApiErrorParser,
) : GrammarRepository {
    override suspend fun getGrammarList(session: SessionSnapshot, levelId: String?, page: Int, limit: Int) =
        errors.callApi({ api.getGrammarList(levelId, page, limit, SessionRequest(session)) }) { it.toGrammarPage() }

    override suspend fun getGrammarLesson(session: SessionSnapshot, grammarLessonId: String) =
        errors.callApi({ api.getGrammarLesson(grammarLessonId, SessionRequest(session)) }) { it.toDomain() }

    override suspend fun getGrammarQuiz(session: SessionSnapshot, grammarLessonId: String, mode: GrammarMode) =
        errors.callApi({ api.getGrammarQuiz(grammarLessonId, mode.toDto(), SessionRequest(session)) }) { it.toDomain() }

    override suspend fun submitGrammarQuiz(session: SessionSnapshot, submission: GrammarQuizSubmission) =
        errors.callApi({ api.submitGrammarQuiz(submission.toDto(), SessionRequest(session)) }) {
            // Shared DTO accepts UNKNOWN for compatibility; it cannot confirm a Grammar submission.
            if (it.kind != QuizKindDto.GRAMMAR_QUIZ) throw SerializationException("Invalid Grammar result kind")
            it.toDomain()
        }
}
