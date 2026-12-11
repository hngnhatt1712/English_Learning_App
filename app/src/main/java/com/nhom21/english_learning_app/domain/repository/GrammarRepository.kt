package com.nhom21.english_learning_app.domain.repository

import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.domain.model.*

interface GrammarRepository {
    suspend fun getGrammarList(
        session: SessionSnapshot, levelId: String? = null, page: Int = 1, limit: Int = 20,
    ): ApiResult<GrammarLessonPage>

    suspend fun getGrammarLesson(session: SessionSnapshot, grammarLessonId: String): ApiResult<GrammarLessonDetail>

    suspend fun getGrammarQuiz(
        session: SessionSnapshot, grammarLessonId: String, mode: GrammarMode = GrammarMode.QUIZ,
    ): ApiResult<GrammarQuestionSet>

    suspend fun submitGrammarQuiz(session: SessionSnapshot, submission: GrammarQuizSubmission): ApiResult<QuizResult>
}
