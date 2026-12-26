package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.domain.model.*
import com.nhom21.english_learning_app.data.repository.RoundRepository
import com.nhom21.english_learning_app.domain.usecase.CheckAnswerUseCase
import com.nhom21.english_learning_app.domain.usecase.GetRoundUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitRoundUseCase
import com.nhom21.english_learning_app.domain.usecase.SwipeVocabularyUseCase
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class RoundRunStarsTest {
    private val dispatcher = StandardTestDispatcher()

    @Before fun setUp() = Dispatchers.setMain(dispatcher)
    @After fun tearDown() = Dispatchers.resetMain()

    @Test
    fun starsFollowTheContractMarks() {
        val expected = mapOf(0 to 0, 69 to 0, 70 to 1, 79 to 1, 80 to 2, 99 to 2, 100 to 3)
        expected.forEach { (correct, stars) -> assertEquals("$correct%", stars, provisionalStars(correct, 100)) }
        assertEquals(0, provisionalStars(0, 0))
        // 69.96% and 79.96% must not be rounded up to the next mark.
        assertEquals(0, provisionalStars(1749, 2500))
        assertEquals(1, provisionalStars(1999, 2500))
        assertEquals(listOf(0, 1, 2, 2, 3), (6..10).map { provisionalStars(it, 10) })
    }

    @Test
    fun choiceRoundIgnoresPreviousBestAndCountsOnlyServerConfirmedAnswers() = runTest {
        val repo = FakeRounds(RoundType.RECOGNITION, (1..10).map { index ->
            Question("q$index", index, "word", null, null,
                QuestionContent.MultipleChoice(listOf(TextOption("right", "a"), TextOption("wrong", "b"))))
        })
        val model = viewModel(repo)
        runCurrent()
        val seen = (1..10).map { index ->
            val before = model.uiState.value as Round2UiState.Question
            assertEquals(index - 1, before.answered)
            model.selectOption("q$index", if (index <= 2) "wrong" else "right")
            model.checkOption("q$index")
            runCurrent()
            val state = model.uiState.value as Round2UiState.Question
            assertEquals(index, state.answered)
            model.nextQuestion("q$index")
            state.runStars
        }
        // Eight of ten: the bar passes the 70% mark after question 7, the star waits for the score.
        assertEquals(listOf(0, 0, 0, 0, 0, 0, 0, 0, 1, 2), seen)
        runCurrent()
        assertTrue(model.uiState.value is Round2UiState.Completed)
        model.retry()
        runCurrent()
        assertEquals(0, (model.uiState.value as Round2UiState.Question).runStars)
    }

    @Test
    fun applicationRetryAfterAWrongAnswerNeverEarnsTheUnit() = runTest {
        val repo = FakeRounds(RoundType.APPLICATION, (1..2).map { index ->
            Question("q$index", index, "Nghĩa", null, null, QuestionContent.FillBlank("A ___", listOf("wrong", "right")))
        })
        val model = viewModel(repo)
        runCurrent()
        fun answer(id: String, token: String) {
            model.selectApplicationToken(id, token)
            model.checkApplicationAnswer(id)
            runCurrent()
        }
        answer("q1", "0")
        model.retryApplicationAnswer("q1")
        assertEquals(1, (model.uiState.value as Round4UiState.Question).answered)
        answer("q1", "1")
        assertTrue((model.uiState.value as Round4UiState.Question).feedback!!.isCorrect)
        model.nextApplicationQuestion("q1")
        answer("q2", "1")
        // One of two units is 50%. Counting the retry would have shown three stars.
        assertEquals(0, (model.uiState.value as Round4UiState.Question).runStars)
    }

    @Test
    fun matchingCountsTheFirstAttemptOfEachLeftItem() = runTest {
        val ids = (1..5).map { "$it" }
        val board = QuestionContent.Matching(
            ids.map { MatchingItem("l$it", it, null) }, ids.map { MatchingItem("r$it", it, null) },
        )
        val repo = FakeRounds(RoundType.MATCHING, listOf(Question("q", 1, "Match", null, null, board)), units = 5)
        val model = viewModel(repo)
        runCurrent()
        fun pair(left: String, right: String): Int {
            model.selectMatchingLeft("q", "l$left")
            model.selectMatchingRight("q", "r$right")
            runCurrent()
            val state = model.uiState.value as Round3UiState.Question
            state.feedback?.let { model.acknowledgeMatchingFeedback("q", it.id) }
            return state.runStars
        }
        assertEquals(0, pair("1", "2"))
        val stars = ids.map { pair(it, it) }
        // The wrong first try of l1 leaves four of five units: 80%, never 100%.
        assertEquals(listOf(0, 0, 0, 0, 2), stars)
        assertTrue((model.uiState.value as Round3UiState.Question).canContinue)
    }

    @Test
    fun learnRoundCountsSkippedCardsAndUndoTakesTheStarBack() = runTest {
        val repo = FakeRounds(RoundType.LEARN, (1..10).map { index ->
            Question("q$index", index, "w$index", null, null, QuestionContent.LearnCard(Vocabulary(
                "w$index", "topic", "level", "w$index", "nghĩa", "noun", "/w/", "Example",
                "http://example.test/i.png", "http://example.test/a.mp3", VocabularyStatus.NEW, false,
            )))
        })
        val model = viewModel(repo)
        runCurrent()
        fun swipe(range: IntRange) = range.forEach {
            model.swipe("w$it", if (it % 2 == 0) Round1Action.Skip else Round1Action.Add)
            advanceUntilIdle()
        }
        swipe(1..6)
        assertEquals(0, (model.uiState.value as Round1UiState.Learning).runStars)
        model.swipe("w7", Round1Action.Skip)
        val lit = model.uiState.value as Round1UiState.Learning
        assertEquals(7 to 1, lit.processedWords to lit.runStars)
        model.undo(requireNotNull(lit.feedback).id)
        val undone = model.uiState.value as Round1UiState.Learning
        assertEquals(6 to 0, undone.processedWords to undone.runStars)
        advanceUntilIdle()
        swipe(7..8)
        assertEquals(2, (model.uiState.value as Round1UiState.Learning).runStars)
        swipe(9..10)
        assertEquals(3, (model.uiState.value as Round1UiState.Finishing).runStars)
    }

    private fun viewModel(repository: RoundRepository) = RoundViewModel(
        roundId = "round",
        getRound = GetRoundUseCase(repository),
        submitRound = SubmitRoundUseCase(repository),
        swipeVocabulary = SwipeVocabularyUseCase(repository),
        checkAnswer = CheckAnswerUseCase(repository),
        preferences = InMemoryPreferencesDataStore(),
    )

    /** Every round here was already finished with three stars; a new run must still open grey. */
    private class FakeRounds(
        private val type: RoundType,
        private val questions: List<Question>,
        private val units: Int = questions.size,
    ) : RoundRepository {
        override suspend fun getRound(roundId: String) = ApiResult.Success(
            RoundDetail(RoundSummary(roundId, "lesson", 1, type, null, ContentStatus.COMPLETED, 3, 100.0, 4, units), questions),
        )

        override suspend fun checkAnswer(questionId: String, answer: Answer): ApiResult<QuestionResult> {
            val (correct, key) = when (answer) {
                is Answer.MultipleChoice -> (answer.optionId == "right") to Answer.MultipleChoice("right")
                is Answer.FillBlank -> (answer.text == "right") to Answer.FillBlank("right")
                is Answer.MatchingCheck -> (answer.pair.leftId.drop(1) == answer.pair.rightId.drop(1)) to null
                else -> error("Unexpected answer")
            }
            return ApiResult.Success(QuestionResult(questionId, correct, key, null))
        }

        override suspend fun submitRound(roundId: String, answers: List<RoundAnswer>) = ApiResult.Success(
            RoundResult(roundId, units, units, 100.0, true, 70, 3, 3, 100.0, false, 5, emptyList(),
                RoundUnlocks(null, false, null, false, null), Streak(1, null, false)),
        )

        override suspend fun vocabularyAction(roundId: String, vocabularyId: String, action: VocabularyAction) =
            ApiResult.Success(VocabularyActionResult(vocabularyId, VocabularyStatus.SKIPPED, false))
    }
}
