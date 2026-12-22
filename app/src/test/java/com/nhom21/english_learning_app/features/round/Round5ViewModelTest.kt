package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.data.remote.dto.FillBlankAnswerDto
import com.nhom21.english_learning_app.data.remote.dto.FillBlankQuestionDto
import com.nhom21.english_learning_app.data.remote.dto.MatchingAnswerDto
import com.nhom21.english_learning_app.data.remote.dto.MatchingCheckAnswerDto
import com.nhom21.english_learning_app.data.remote.dto.MatchingItemDto
import com.nhom21.english_learning_app.data.remote.dto.MatchingPairDto
import com.nhom21.english_learning_app.data.remote.dto.MatchingPairResultDto
import com.nhom21.english_learning_app.data.remote.dto.MatchingQuestionDto
import com.nhom21.english_learning_app.data.remote.dto.MultipleChoiceAnswerDto
import com.nhom21.english_learning_app.data.remote.dto.MultipleChoiceQuestionDto
import com.nhom21.english_learning_app.data.remote.dto.PictureChoiceAnswerDto
import com.nhom21.english_learning_app.data.remote.dto.PictureChoiceQuestionDto
import com.nhom21.english_learning_app.data.remote.dto.PictureOptionDto
import com.nhom21.english_learning_app.data.remote.dto.QuestionDto
import com.nhom21.english_learning_app.data.remote.dto.QuestionResultDto
import com.nhom21.english_learning_app.data.remote.dto.RoundDetailDto
import com.nhom21.english_learning_app.data.remote.dto.RoundResultDto
import com.nhom21.english_learning_app.data.remote.dto.SentenceOrderAnswerDto
import com.nhom21.english_learning_app.data.remote.dto.SentenceOrderQuestionDto
import com.nhom21.english_learning_app.data.remote.dto.StreakDto
import com.nhom21.english_learning_app.data.remote.dto.SubmitRoundAnswer
import com.nhom21.english_learning_app.data.remote.dto.TextOptionDto
import com.nhom21.english_learning_app.data.remote.dto.TranslateAnswerDto
import com.nhom21.english_learning_app.data.remote.dto.TranslateQuestionDto
import com.nhom21.english_learning_app.data.remote.dto.TranslationDirectionDto
import com.nhom21.english_learning_app.data.remote.dto.UnknownQuestionDto
import com.nhom21.english_learning_app.data.remote.dto.UnlocksDto
import com.nhom21.english_learning_app.data.remote.mapper.toCheckDto
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.data.remote.mapper.toDto
import com.nhom21.english_learning_app.data.repository.RoundRepository
import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.MatchingPair
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.domain.model.RoundAnswer
import com.nhom21.english_learning_app.domain.model.RoundDetail
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.VocabularyAction
import com.nhom21.english_learning_app.domain.usecase.CheckAnswerUseCase
import com.nhom21.english_learning_app.domain.usecase.GetRoundUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitRoundUseCase
import com.nhom21.english_learning_app.domain.usecase.SwipeVocabularyUseCase
import com.nhom21.english_learning_app.features.review.RepairedItems
import com.nhom21.english_learning_app.features.review.ResultUnlock
import com.nhom21.english_learning_app.features.review.presentation
import java.util.Locale
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class Round5ViewModelTest {
    private val dispatcher = StandardTestDispatcher()
    private val choice = MultipleChoiceQuestionDto(
        "choice", 1, "Pick a word", null, null, listOf(TextOptionDto("o-text", "Cat")),
    )
    private val matching = MatchingQuestionDto(
        "matching", 2, "Match", null, null,
        listOf(MatchingItemDto("l1", "Cat", null), MatchingItemDto("l2", "Dog", null)),
        listOf(MatchingItemDto("r2", "Chó", null), MatchingItemDto("r1", "Mèo", null)),
    )
    private val picture = PictureChoiceQuestionDto(
        "picture", 3, "Pick a picture", null, null, listOf(PictureOptionDto("o-picture", "https://example.test/cat")),
    )
    private val fill = FillBlankQuestionDto(
        "fill", 4, "Fill the blank", null, null, "A ___", listOf("cat"),
    )
    private val tokens = listOf(TextOptionDto("t2", "swim"), TextOptionDto("t1", "I"))
    private val translate = TranslateQuestionDto(
        "translate", 5, "Translate", null, null, "Tôi bơi", TranslationDirectionDto.VI_TO_EN, tokens,
    )
    private val order = SentenceOrderQuestionDto("order", 6, "Put in order", null, null, tokens)

    @Before fun setUp() = Dispatchers.setMain(dispatcher)
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun mixedQuestionsUseServerOrderAndSendContractAnswersIncludingMatchingAttempts() = runTest {
        val repo = FakeRounds(listOf(order, picture, translate, choice, fill, matching))
        val model = viewModel(repo)
        runCurrent()

        model.selectOption("choice", "o-text")
        model.checkOption("choice")
        runCurrent()
        model.nextQuestion("choice")

        val wrong = MatchingPair("l1", "r2")
        val correct = MatchingPair("l1", "r1")
        val second = MatchingPair("l2", "r2")
        repo.failNextCheck = true
        model.selectPair(wrong)
        runCurrent()
        assertEquals("l1", model.matchingState.selectedLeftId)
        assertEquals("r2", model.matchingState.selectedRightId)
        assertTrue(model.matchingState.attempts.isEmpty())
        model.retryReviewPair("matching")
        runCurrent()
        model.acknowledgeMatchingFeedback("matching", requireNotNull(model.matchingState.feedback).id)
        model.selectPair(correct)
        runCurrent()
        model.selectPair(second)
        runCurrent()
        model.nextMatchingQuestion("matching")

        model.selectOption("picture", "o-picture")
        model.checkOption("picture")
        runCurrent()
        model.nextQuestion("picture")

        model.selectApplicationToken("fill", "0")
        model.checkApplicationAnswer("fill")
        runCurrent()
        model.nextApplicationQuestion("fill")

        for (question in listOf("translate", "order")) {
            model.selectApplicationToken(question, "t1")
            model.selectApplicationToken(question, "t2")
            model.checkApplicationAnswer(question)
            runCurrent()
            model.nextApplicationQuestion(question)
        }
        runCurrent()

        assertEquals(
            listOf(
                "choice" to MultipleChoiceAnswerDto("o-text"),
                "matching" to MatchingCheckAnswerDto("l1", "r2"),
                "matching" to MatchingCheckAnswerDto("l1", "r2"),
                "matching" to MatchingCheckAnswerDto("l1", "r1"),
                "matching" to MatchingCheckAnswerDto("l2", "r2"),
                "picture" to PictureChoiceAnswerDto("o-picture"),
                "fill" to FillBlankAnswerDto("cat"),
                "translate" to TranslateAnswerDto(tokenIds = listOf("t1", "t2")),
                "order" to SentenceOrderAnswerDto(listOf("t1", "t2")),
            ),
            repo.checks.map { (id, answer) -> id to answer.toCheckDto() },
        )
        assertEquals(
            listOf(
                SubmitRoundAnswer("choice", MultipleChoiceAnswerDto("o-text")),
                SubmitRoundAnswer(
                    "matching",
                    MatchingAnswerDto(
                        pairs = listOf(MatchingPairDto("l1", "r1"), MatchingPairDto("l2", "r2")),
                        attempts = listOf(
                            MatchingPairDto("l1", "r2"), MatchingPairDto("l1", "r1"), MatchingPairDto("l2", "r2"),
                        ),
                    ),
                ),
                SubmitRoundAnswer("picture", PictureChoiceAnswerDto("o-picture")),
                SubmitRoundAnswer("fill", FillBlankAnswerDto("cat")),
                SubmitRoundAnswer("translate", TranslateAnswerDto(tokenIds = listOf("t1", "t2"))),
                SubmitRoundAnswer("order", SentenceOrderAnswerDto(listOf("t1", "t2"))),
            ),
            repo.submissions.single().map(RoundAnswer::toDto),
        )
    }

    @Test
    fun submitRetryPreservesPayloadAndRepairKeepsMappedServerResult() = runTest {
        val repo = FakeRounds(listOf(matching, picture, choice))
        val pending = CompletableDeferred<ApiResult<RoundResult>>()
        val dto = RoundResultDto(
            roundId = "review", totalQuestions = 4, correctCount = 3, scorePercent = 75.0,
            passed = true, passThresholdPercent = 70, stars = 1, bestStars = 1, bestScorePercent = 75.0,
            isNewBest = true, attempts = 1,
            results = listOf(
                QuestionResultDto("choice", true, MultipleChoiceAnswerDto("o-text"), null),
                QuestionResultDto("matching", false, null, null, listOf(
                    MatchingPairResultDto("l1", false), MatchingPairResultDto("l2", true),
                )),
                QuestionResultDto("picture", true, PictureChoiceAnswerDto("o-picture"), null),
            ),
            unlocks = UnlocksDto(null, true, "next-topic", false, null),
            streak = StreakDto(5, "2026-12-07", true),
        )
        repo.submit = { if (repo.submissions.size == 1) pending.await() else ApiResult.Success(dto.toDomain()) }
        val model = viewModel(repo)
        runCurrent()
        model.selectOption("choice", "o-text")
        model.checkOption("choice")
        runCurrent()
        model.nextQuestion("choice")
        model.selectPair(MatchingPair("l1", "r2"))
        runCurrent()
        model.acknowledgeMatchingFeedback("matching", requireNotNull(model.matchingState.feedback).id)
        model.selectPair(MatchingPair("l1", "r1"))
        runCurrent()
        model.selectPair(MatchingPair("l2", "r2"))
        runCurrent()
        model.nextMatchingQuestion("matching")
        model.selectOption("picture", "o-picture")
        model.checkOption("picture")
        runCurrent()

        model.nextQuestion("picture")
        model.nextQuestion("picture")
        model.retry()
        runCurrent()
        assertEquals(1, repo.submissions.size)
        assertFalse(model.hasSubmittedReview)
        pending.complete(failure(ApiErrorType.NETWORK))
        runCurrent()
        assertEquals(Round5UiState.Submitting(ApiErrorType.NETWORK), model.uiState.value)
        model.retry()
        model.retry()
        runCurrent()
        assertEquals(repo.submissions.first(), repo.submissions.last())
        assertEquals(2, repo.submissions.size)
        assertEquals(Round5UiState.RepairIntro(1), model.uiState.value)
        assertTrue(model.hasSubmittedReview)

        model.startRoundRepair()
        assertEquals(listOf("l1"), model.matchingState.question.left.map { it.id })
        model.selectPair(MatchingPair("l1", "r1"))
        runCurrent()
        model.nextMatchingQuestion("matching")
        runCurrent()
        val state = model.uiState.value as Round5UiState.Completed
        assertEquals(dto.toDomain(), state.result)
        val result = state.result.presentation(state.repairedCount, state.repairTotal, Locale.US)
        assertEquals("75.0", result.score)
        assertEquals(1, result.stars)
        assertEquals(1, state.result.bestStars)
        assertEquals(75.0, state.result.bestScorePercent)
        assertTrue(result.isNewBest)
        assertEquals(ResultUnlock.TopicCompleted, result.unlock)
        assertEquals("next-topic", state.result.unlocks.nextTopicId)
        assertEquals(5, result.streakDays)
        assertEquals(RepairedItems(1, 1), result.repaired)
        assertEquals(2, repo.submissions.size)

        model.retry()
        runCurrent()
        val retried = model.uiState.value as Round2UiState.Question
        assertEquals("choice", retried.question.id)
        assertEquals(2, repo.submissions.size)
    }

    @Test
    fun lockedEmptyAndUnknownContentNeverStartOrSubmitFinalReview() = runTest {
        val locked = FakeRounds(listOf(choice), loadError = ApiErrorType.ROUND_LOCKED)
        val empty = FakeRounds(emptyList())
        val unknown = FakeRounds(listOf(UnknownQuestionDto("unknown", 1, "Unknown")))
        val lockedModel = viewModel(locked)
        val emptyModel = viewModel(empty)
        val unknownModel = viewModel(unknown)
        runCurrent()

        assertEquals(Round1UiState.Locked, lockedModel.uiState.value)
        assertEquals(Round5UiState.Error(RoundMessage.Empty), emptyModel.uiState.value)
        assertEquals(Round5UiState.Error(RoundMessage.UpdateRequired), unknownModel.uiState.value)
        assertTrue(listOf(locked, empty, unknown).all { it.checks.isEmpty() && it.submissions.isEmpty() })
    }

    private val RoundViewModel.matchingState get() = uiState.value as Round3UiState.Question

    private fun RoundViewModel.selectPair(pair: MatchingPair) {
        selectMatchingLeft("matching", pair.leftId)
        selectMatchingRight("matching", pair.rightId)
    }

    private fun viewModel(repo: RoundRepository) = RoundViewModel(
        "review", GetRoundUseCase(repo), SubmitRoundUseCase(repo), SwipeVocabularyUseCase(repo),
        CheckAnswerUseCase(repo), InMemoryPreferencesDataStore(), expectsFinalReview = true,
    )

    private class FakeRounds(
        private val questions: List<QuestionDto>,
        private val loadError: ApiErrorType? = null,
    ) : RoundRepository {
        val checks = mutableListOf<Pair<String, Answer>>()
        val submissions = mutableListOf<List<RoundAnswer>>()
        var failNextCheck = false
        var submit: suspend () -> ApiResult<RoundResult> = { failure(ApiErrorType.NETWORK) }

        override suspend fun getRound(roundId: String): ApiResult<RoundDetail> =
            loadError?.let(::failure) ?: ApiResult.Success(RoundDetailDto(
                roundId, "lesson", 5, "review", "Final review", "unlocked", 0, null, 0,
                questions.sumOf { question -> if (question is MatchingQuestionDto) question.left.size else 1 },
                questions,
            ).toDomain())

        override suspend fun checkAnswer(questionId: String, answer: Answer): ApiResult<QuestionResult> {
            checks += questionId to answer
            if (failNextCheck) {
                failNextCheck = false
                return failure(ApiErrorType.NETWORK)
            }
            val pair = (answer as? Answer.MatchingCheck)?.pair
            return ApiResult.Success(QuestionResult(
                questionId,
                isCorrect = pair == null || pair.leftId.takeLast(1) == pair.rightId.takeLast(1),
                correctAnswer = answer.takeIf { pair == null },
                explanation = null,
            ))
        }

        override suspend fun submitRound(roundId: String, answers: List<RoundAnswer>): ApiResult<RoundResult> {
            submissions += answers
            return submit()
        }

        override suspend fun vocabularyAction(roundId: String, vocabularyId: String, action: VocabularyAction) =
            error("Unexpected vocabulary action")
    }

    private companion object {
        fun failure(type: ApiErrorType) = ApiResult.Failure(ApiFailure(type, "Test failure"))
    }
}
