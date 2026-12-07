package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.MainDispatcherRule
import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.MatchingPair
import com.nhom21.english_learning_app.domain.model.QuestionContent
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class Round5DemoViewModelTest {
    @get:Rule
    val mainDispatcher = MainDispatcherRule()

    @Test
    fun allSixQuestionTypesCompleteAndRetryKeepsTheBestResult() = runTest {
        val model = Round5DemoViewModel()
        completeMain(model)
        val first = model.uiState.value as Round5UiState.Completed
        assertEquals(10, first.result.totalQuestions)
        assertEquals(10, first.result.correctCount)
        assertEquals(3, first.result.stars)
        assertEquals(100.0, first.result.scorePercent, 0.0)
        assertTrue(first.result.unlocks.topicCompleted)
        assertTrue(first.result.unlocks.levelCompleted)

        model.restart()
        completeMain(model, wrongMeaning = true)
        model.finishRepair()
        val retry = model.uiState.value as Round5UiState.Completed
        assertEquals(2, retry.result.stars)
        assertEquals(3, retry.result.bestStars)
        assertEquals(100.0, retry.result.bestScorePercent!!, 0.0)
        assertEquals(2, retry.result.attempts)
        assertFalse(retry.result.isNewBest)
    }

    @Test
    fun repairingTheWrongChoicePreservesTheOriginalResult() = runTest {
        val model = Round5DemoViewModel()
        completeMain(model, wrongMeaning = true)
        assertEquals(Round5UiState.RepairIntro(1), model.uiState.value)
        model.finishRepair()
        val skipped = model.uiState.value as Round5UiState.Completed
        assertEquals(0, skipped.repairedCount)
        assertEquals(1, skipped.repairTotal)
        assertEquals(90.0, skipped.result.scorePercent, 0.0)

        model.restart()
        completeMain(model, wrongMeaning = true)
        model.startRepair()
        val repair = (model.uiState.value as Round5UiState.Question.Choice).state
        assertEquals(RepairProgress(0, 1, 2), repair.repair)
        model.selectOption("meaning", "grape")
        model.checkOption("meaning")
        advanceUntilIdle()
        model.next("meaning")
        val completed = model.uiState.value as Round5UiState.Completed
        assertEquals(1, completed.repairedCount)
        assertEquals(1, completed.repairTotal)
        assertEquals(90.0, completed.result.scorePercent, 0.0)
        assertEquals(2, completed.result.stars)
    }

    @Test
    fun firstWrongPairRemainsWrongAndRepairTargetsOnlyThatLeftItem() = runTest {
        val model = Round5DemoViewModel()
        completeMain(model, wrongPair = true)
        assertEquals(Round5UiState.RepairIntro(1), model.uiState.value)
        model.startRepair()
        val state = (model.uiState.value as Round5UiState.Question.Matching).state
        assertEquals(listOf("grape"), state.question.left.map { it.id })
        model.selectLeft("matching", "grape")
        model.selectRight("matching", "grape")
        advanceUntilIdle()
        model.next("matching")
        val completed = model.uiState.value as Round5UiState.Completed
        assertEquals(9, completed.result.correctCount)
        assertEquals(2, completed.result.stars)
        assertEquals(1, completed.repairedCount)
        assertEquals(1, completed.repairTotal)
        assertEquals(1, completed.result.attempts)
    }

    @Test
    fun restartCancelsPendingFeedbackAndRejectsDuplicateCheck() = runTest {
        val model = Round5DemoViewModel()
        model.selectOption("meaning", "grape")
        model.checkOption("meaning")
        val checking = model.uiState.value
        model.checkOption("meaning")
        model.selectOption("meaning", "pear")
        assertSame(checking, model.uiState.value)
        model.restart()
        advanceUntilIdle()
        val question = (model.uiState.value as Round5UiState.Question.Choice).state
        assertNull(question.feedback)
        assertNull(question.selectedOptionId)
        assertFalse(question.checking)
        assertEquals(1, model.run.value)
    }

    @Test
    fun fixtureUsesSeventyEightyAndOneHundredPercentStarThresholds() {
        val correct = linkedMapOf<String, Answer>(
            "meaning" to Answer.MultipleChoice("grape"),
            "picture" to Answer.PictureChoice("strawberry"),
            "matching" to Answer.Matching(
                pairs = listOf("grape", "strawberry", "watermelon", "pear", "cherry").map { MatchingPair(it, it) },
                attempts = listOf("grape", "strawberry", "watermelon", "pear", "cherry").map { MatchingPair(it, it) },
            ),
            "translate" to Answer.Translate(listOf("i", "like", "fruit")),
            "fill" to Answer.FillBlank("grapes"),
            "order" to Answer.SentenceOrder(listOf("we", "eat", "them", "after", "lunch")),
        )
        val wrongIds = listOf("meaning", "picture", "translate", "fill")
        val expectedStars = listOf(3, 2, 2, 1, 0)
        expectedStars.forEachIndexed { wrongCount, stars ->
            val answers = correct.filterKeys { it !in wrongIds.take(wrongCount) }
            val result = Round5DemoFixture.submit(answers, 1, 0, null)
            assertEquals((10 - wrongCount) * 10.0, result.scorePercent, 0.0)
            assertEquals(stars, result.stars)
            assertEquals(wrongCount <= 3, result.passed)
        }
    }

    private fun TestScope.completeMain(
        model: Round5DemoViewModel,
        wrongMeaning: Boolean = false,
        wrongPair: Boolean = false,
    ) {
        model.selectOption("meaning", if (wrongMeaning) "pear" else "grape")
        model.checkOption("meaning")
        advanceUntilIdle()
        model.next("meaning")

        model.selectOption("picture", "strawberry")
        model.checkOption("picture")
        advanceUntilIdle()
        model.next("picture")

        val matching = Round5DemoFixture.questions[2].content as QuestionContent.Matching
        if (wrongPair) {
            model.selectLeft("matching", "grape")
            model.selectRight("matching", "pear")
            advanceUntilIdle()
            val feedback = (model.uiState.value as Round5UiState.Question.Matching).state.feedback!!
            model.clearPairFeedback("matching", feedback.id)
        }
        matching.left.forEach {
            model.selectLeft("matching", it.id)
            model.selectRight("matching", it.id)
            advanceUntilIdle()
        }
        model.next("matching")

        listOf("i", "like", "fruit").forEach { model.selectToken("translate", it) }
        model.checkApplication("translate")
        advanceUntilIdle()
        model.next("translate")

        model.typeAnswer("fill", "grapes")
        model.checkApplication("fill")
        advanceUntilIdle()
        model.next("fill")

        listOf("we", "eat", "them", "after", "lunch").forEach { model.selectToken("order", it) }
        model.checkApplication("order")
        advanceUntilIdle()
        model.next("order")
        advanceUntilIdle()
    }
}
