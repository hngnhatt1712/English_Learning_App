package com.nhom21.english_learning_app.data.repository

import com.nhom21.english_learning_app.core.network.*
import com.nhom21.english_learning_app.data.remote.api.QuestionApi
import com.nhom21.english_learning_app.data.remote.api.VocabularyApi
import com.nhom21.english_learning_app.data.remote.dto.CheckAnswerRequest
import com.nhom21.english_learning_app.data.remote.dto.SubmitVocabularyQuizRequest
import com.nhom21.english_learning_app.data.remote.mapper.*
import com.nhom21.english_learning_app.domain.model.*
import javax.inject.Inject
import javax.inject.Singleton

interface VocabularyQuizRepository {
    suspend fun get(session: SessionSnapshot, topicId: String, count: Int): ApiResult<VocabularyQuiz>
    suspend fun check(session: SessionSnapshot, questionId: String, answer: Answer): ApiResult<QuestionResult>
    suspend fun submit(session: SessionSnapshot, topicId: String, answers: List<QuizAnswer>): ApiResult<QuizResult>
}

@Singleton
class VocabularyQuizRepositoryImpl @Inject constructor(
    private val vocabularyApi: VocabularyApi,
    private val questionApi: QuestionApi,
    private val errors: ApiErrorParser,
) : VocabularyQuizRepository {
    override suspend fun get(session: SessionSnapshot, topicId: String, count: Int) =
        errors.callApi({ vocabularyApi.getVocabularyQuiz(topicId, count, SessionRequest(session)) }) { it.toDomain() }

    override suspend fun check(session: SessionSnapshot, questionId: String, answer: Answer) =
        errors.callApi({ questionApi.checkAnswer(questionId, CheckAnswerRequest(answer.toCheckDto()), SessionRequest(session)) }) {
            it.toDomain()
        }

    override suspend fun submit(session: SessionSnapshot, topicId: String, answers: List<QuizAnswer>) =
        errors.callApi({ vocabularyApi.submitVocabularyQuiz(
            SubmitVocabularyQuizRequest(topicId, answers.map { it.toDto() }), SessionRequest(session),
        ) }) { it.toDomain() }
}
