package com.nhom21.english_learning_app.features.round

import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.MatchingItem
import com.nhom21.english_learning_app.domain.model.MatchingPair
import com.nhom21.english_learning_app.domain.model.MatchingPairResult
import com.nhom21.english_learning_app.domain.model.PictureOption
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.RoundUnlocks
import com.nhom21.english_learning_app.domain.model.Streak
import com.nhom21.english_learning_app.domain.model.TextOption

/** Local sample responses used by the debug Round 5 demo. */
internal object Round5DemoFixture {
    const val RoundId = "round5-demo"
    const val TopicName = "Trái cây"
    private val words = listOf(
        "grape" to "quả nho",
        "strawberry" to "quả dâu tây",
        "watermelon" to "quả dưa hấu",
        "pear" to "quả lê",
        "cherry" to "quả anh đào",
    )

    val questions = listOf(
        Question(
            "meaning", 1, "Từ «grape» nghĩa là gì?", null, null,
            QuestionContent.MultipleChoice(
                listOf(TextOption("pear", "quả lê"), TextOption("grape", "quả nho"),
                    TextOption("cherry", "quả anh đào"), TextOption("strawberry", "quả dâu tây")),
            ),
        ),
        Question(
            "picture", 2, "strawberry", null, null,
            QuestionContent.PictureChoice(
                listOf("pear", "strawberry", "grape", "cherry").map { PictureOption(it, it) },
            ),
        ),
        Question(
            "matching", 3, "Ghép từ với nghĩa", null, null,
            QuestionContent.Matching(
                left = words.map { (word, _) -> MatchingItem(word, word, null) },
                right = listOf(3, 4, 0, 2, 1).map { index ->
                    MatchingItem(words[index].first, words[index].second, null)
                },
            ),
        ),
        round4Translate.copy(order = 4),
        round4Fill.copy(
            order = 5,
            prompt = "Đây là những quả nho.",
            content = QuestionContent.FillBlank("These are ___.", null),
        ),
        round4Order.copy(order = 6),
    )

    private val expected = mapOf(
        "meaning" to Answer.MultipleChoice("grape"),
        "picture" to Answer.PictureChoice("strawberry"),
        "matching" to Answer.Matching(words.map { (word, _) -> MatchingPair(word, word) }),
        "translate" to Answer.Translate(listOf("i", "like", "fruit")),
        "fill" to Answer.FillBlank("grapes"),
        "order" to Answer.SentenceOrder(listOf("we", "eat", "them", "after", "lunch")),
    )

    fun scoringUnits(question: Question): Int =
        (question.content as? QuestionContent.Matching)?.left?.size ?: 1

    val totalUnits = questions.sumOf(::scoringUnits)

    fun check(questionId: String, answer: Answer?): QuestionResult {
        if (answer is Answer.MatchingCheck) {
            val expectedPairs = (expected.getValue(questionId) as Answer.Matching).pairs
            return QuestionResult(questionId, answer.pair in expectedPairs, null, null)
        }
        val correct = expected.getValue(questionId)
        val matches = when {
            correct is Answer.FillBlank && answer is Answer.FillBlank ->
                answer.text.trim().equals(correct.text, ignoreCase = true)
            questionId == "translate" && answer is Answer.TranslateText ->
                answer.text.trim().trimEnd('.').equals("I like strawberries", ignoreCase = true)
            else -> answer == correct
        }
        return QuestionResult(questionId, matches, correct, null)
    }

    fun submit(
        answers: Map<String, Answer>,
        attempt: Int,
        previousStars: Int,
        previousScore: Double?,
    ): RoundResult {
        val results = questions.map { question ->
            if (question.content is QuestionContent.Matching) {
                val answer = answers[question.id] as? Answer.Matching
                val expectedPairs = (expected.getValue(question.id) as Answer.Matching).pairs
                val pairs = question.content.left.map { left ->
                    val first = answer?.attempts?.firstOrNull { it.leftId == left.id }
                    MatchingPairResult(left.id, first != null && first in expectedPairs)
                }
                QuestionResult(question.id, pairs.all { it.isCorrect }, null, null, pairs)
            } else check(question.id, answers[question.id])
        }
        val count = results.sumOf { it.pairResults?.count { pair -> pair.isCorrect } ?: if (it.isCorrect) 1 else 0 }
        val passed = count * 100 >= totalUnits * 70
        val stars = when {
            count == totalUnits -> 3
            count * 100 >= totalUnits * 80 -> 2
            passed -> 1
            else -> 0
        }
        val percent = (count * 1000 / totalUnits) / 10.0
        return RoundResult(
            roundId = RoundId,
            totalQuestions = totalUnits,
            correctCount = count,
            scorePercent = percent,
            passed = passed,
            passThresholdPercent = 70,
            stars = stars,
            bestStars = maxOf(previousStars, stars),
            bestScorePercent = maxOf(previousScore ?: percent, percent),
            isNewBest = previousScore == null || percent > previousScore,
            attempts = attempt,
            results = results,
            unlocks = RoundUnlocks(null, passed, null, passed, "demo-level-a2".takeIf { passed }),
            streak = Streak(5, "2026-12-07", true),
        )
    }
}
