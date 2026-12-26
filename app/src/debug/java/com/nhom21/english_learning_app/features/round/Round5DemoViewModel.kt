package com.nhom21.english_learning_app.features.round

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.MatchingPair
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.RoundType
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/** Complete mixed-question UI flow backed by debug sample responses. */
internal class Round5DemoViewModel : ViewModel() {
    private val mutableState = MutableStateFlow<Round5UiState>(Round5UiState.Loading)
    val uiState = mutableState.asStateFlow()
    private val mutableRun = MutableStateFlow(0)
    val run = mutableRun.asStateFlow()
    private val answers = linkedMapOf<String, Answer>()
    private var repair: RoundRepairSession? = null
    private var operation: Job? = null
    private var attempts = 0
    private var bestStars = 0
    private var bestScore: Double? = null
    private var sequence = 0L

    init {
        showQuestion(0)
    }

    fun restart() {
        operation?.cancel()
        answers.clear()
        repair = null
        mutableRun.value += 1
        showQuestion(0)
    }

    private fun showQuestion(index: Int) {
        val session = repair
        val questions = session?.questions ?: Round5DemoFixture.questions
        val question = questions[index]
        val number = index + 1
        val total = questions.size
        val progress = session?.progress
        val runStars = (session?.result ?: Round5DemoFixture.submit(answers, 0, 0, null)).stars
        mutableState.value = when (val content = question.content) {
            is QuestionContent.MultipleChoice, is QuestionContent.PictureChoice -> {
                val options = when (content) {
                    is QuestionContent.MultipleChoice -> content.options.map { Round2Option(it.id, it.text) }
                    is QuestionContent.PictureChoice -> content.options.map { Round2Option(it.id, imageUrl = it.imageUrl) }
                    else -> emptyList()
                }
                Round5UiState.Question.Choice(
                    Round2UiState.Question(
                        Round2Question(
                            question.id,
                            if (content is QuestionContent.PictureChoice) Round2Variant.Picture else Round2Variant.Text,
                            question.prompt, options, imageUrl = question.imageUrl, audioUrl = question.audioUrl,
                        ),
                        number, total, runStars = runStars, repair = progress,
                    ),
                )
            }
            is QuestionContent.Matching -> Round5UiState.Question.Matching(
                Round3UiState.Question(
                    question = MatchingQuestion(question.id, question.prompt, content.left, content.right),
                    number = number,
                    questionCount = total,
                    totalQuestions = progress?.total ?: Round5DemoFixture.totalUnits,
                    runStars = runStars,
                    completedPairsBefore = progress?.repairedCount
                        ?: questions.take(index).sumOf(Round5DemoFixture::scoringUnits),
                    isRepair = session != null,
                ),
            )
            else -> Round5UiState.Question.Application(
                Round4UiState.Question(question, number, total, repair = progress, runStars = runStars),
            )
        }
    }

    private fun choice(id: String): Round2UiState.Question? =
        (mutableState.value as? Round5UiState.Question.Choice)?.state?.takeIf {
            it.question.id == id && !it.checking && it.feedback == null
        }

    fun selectOption(questionId: String, optionId: String) {
        val state = choice(questionId) ?: return
        if (state.question.options.none { it.id == optionId }) return
        mutableState.value = Round5UiState.Question.Choice(state.copy(selectedOptionId = optionId))
    }

    fun checkOption(questionId: String) {
        val state = choice(questionId) ?: return
        val selected = state.selectedOptionId ?: return
        val answer = if (state.question.variant == Round2Variant.Picture) Answer.PictureChoice(selected)
            else Answer.MultipleChoice(selected)
        respond(Round5UiState.Question.Choice(state.copy(checking = true))) {
            val result = Round5DemoFixture.check(questionId, answer)
            val correctId = when (val correct = result.correctAnswer) {
                is Answer.MultipleChoice -> correct.optionId
                is Answer.PictureChoice -> correct.optionId
                else -> null
            }
            if (repair == null) answers.putIfAbsent(questionId, answer)
            val progress = if (result.isCorrect) resolveRepair(questionId) else state.repair
            Round5UiState.Question.Choice(state.copy(
                feedback = Round2Feedback(result.isCorrect, correctId), repair = progress,
            ))
        }
    }

    fun retryChoice(questionId: String) {
        val state = (mutableState.value as? Round5UiState.Question.Choice)?.state ?: return
        if (state.question.id == questionId && state.repair != null && state.feedback?.isCorrect == false) {
            mutableState.value = Round5UiState.Question.Choice(state.copy(feedback = null))
        }
    }

    private fun application(id: String): Round4UiState.Question? =
        (mutableState.value as? Round5UiState.Question.Application)?.state?.takeIf {
            it.question.id == id && !it.checking && it.feedback == null
        }

    fun selectToken(questionId: String, tokenId: String) {
        val state = application(questionId) ?: return
        if (state.keyboard || state.tokens.none { it.id == tokenId }) return
        val selected = when {
            tokenId in state.selectedIds -> state.selectedIds - tokenId
            state.question.content is QuestionContent.FillBlank -> listOf(tokenId)
            else -> state.selectedIds + tokenId
        }
        mutableState.value = Round5UiState.Question.Application(state.copy(selectedIds = selected))
    }

    fun typeAnswer(questionId: String, text: String) {
        val state = application(questionId)?.takeIf { it.keyboard } ?: return
        mutableState.value = Round5UiState.Question.Application(state.copy(draft = text))
    }

    fun toggleKeyboard(questionId: String) {
        val state = application(questionId) ?: return
        if (state.question.content is QuestionContent.Translate) {
            mutableState.value = Round5UiState.Question.Application(state.copy(keyboard = !state.keyboard))
        }
    }

    fun checkApplication(questionId: String) {
        val state = application(questionId) ?: return
        val answer = state.answer() ?: return
        respond(Round5UiState.Question.Application(state.copy(checking = true))) {
            val result = Round5DemoFixture.check(questionId, answer)
            if (repair == null) answers.putIfAbsent(questionId, answer)
            val progress = if (result.isCorrect) resolveRepair(questionId) else state.repair
            Round5UiState.Question.Application(state.copy(feedback = result, repair = progress))
        }
    }

    fun retryApplication(questionId: String) {
        val state = (mutableState.value as? Round5UiState.Question.Application)?.state ?: return
        if (state.question.id == questionId && state.feedback?.isCorrect == false) {
            mutableState.value = Round5UiState.Question.Application(state.copy(
                feedback = null, draft = "", selectedIds = emptyList(),
            ))
        }
    }

    private fun matching(id: String): Round3UiState.Question? =
        (mutableState.value as? Round5UiState.Question.Matching)?.state?.takeIf {
            it.question.id == id && it.pendingPair == null && it.feedback?.isCorrect != false
        }

    fun selectLeft(questionId: String, leftId: String) {
        val state = matching(questionId) ?: return
        if (state.question.left.none { it.id == leftId } || state.pairs.any { it.leftId == leftId }) return
        selectPair(state.copy(selectedLeftId = leftId))
    }

    fun selectRight(questionId: String, rightId: String) {
        val state = matching(questionId) ?: return
        if (state.question.right.none { it.id == rightId } || state.pairs.any { it.rightId == rightId }) return
        selectPair(state.copy(selectedRightId = rightId))
    }

    private fun selectPair(state: Round3UiState.Question) {
        val left = state.selectedLeftId
        val right = state.selectedRightId
        if (left == null || right == null) {
            mutableState.value = Round5UiState.Question.Matching(state.copy(feedback = null))
            return
        }
        val pair = MatchingPair(left, right)
        respond(Round5UiState.Question.Matching(state.copy(pendingPair = pair, feedback = null))) {
            val result = Round5DemoFixture.check(state.question.id, Answer.MatchingCheck(pair))
            if (result.isCorrect) resolveRepair(state.question.id, left)
            Round5UiState.Question.Matching(state.copy(
                selectedLeftId = null, selectedRightId = null,
                feedback = MatchingFeedback(++sequence, pair, result.isCorrect),
                pairs = if (result.isCorrect) state.pairs + pair else state.pairs,
                attempts = if (state.isRepair) state.attempts else state.attempts + pair,
            ))
        }
    }

    fun clearPairFeedback(questionId: String, feedbackId: Long) {
        val state = (mutableState.value as? Round5UiState.Question.Matching)?.state ?: return
        if (state.question.id == questionId && state.feedback?.id == feedbackId) {
            mutableState.value = Round5UiState.Question.Matching(state.copy(feedback = null))
        }
    }

    fun next(questionId: String) {
        val number = when (val current = mutableState.value) {
            is Round5UiState.Question.Choice -> {
                val state = current.state
                if (state.question.id != questionId || state.checking || state.feedback == null ||
                    (state.repair != null && !state.feedback.isCorrect)) return
                state.number
            }
            is Round5UiState.Question.Application -> {
                val state = current.state
                if (state.question.id != questionId || state.checking || state.feedback == null ||
                    (state.repair != null && !state.feedback.isCorrect)) return
                state.number
            }
            is Round5UiState.Question.Matching -> {
                val state = current.state
                if (state.question.id != questionId || !state.canContinue) return
                if (!state.isRepair) answers[questionId] = Answer.Matching(state.pairs, state.attempts)
                state.number
            }
            else -> return
        }
        val total = repair?.questions?.size ?: Round5DemoFixture.questions.size
        if (number < total) showQuestion(number)
        else if (repair != null) finishRepair() else submit()
    }

    private fun submit() {
        respond(Round5UiState.Submitting()) {
            val result = Round5DemoFixture.submit(answers, ++attempts, bestStars, bestScore)
            bestStars = result.bestStars
            bestScore = result.bestScorePercent
            val session = buildRepairSession(result, ++sequence, RoundType.REVIEW, Round5DemoFixture.questions)
            repair = session
            if (session.items.isEmpty()) completed(session)
            else Round5UiState.RepairIntro(session.items.size)
        }
    }

    fun startRepair() {
        if (mutableState.value !is Round5UiState.RepairIntro) return
        val session = repair ?: return
        if (session.items.isNotEmpty()) showQuestion(0)
    }

    fun finishRepair() {
        val session = repair ?: return
        operation?.cancel()
        mutableState.value = completed(session)
    }

    private fun completed(session: RoundRepairSession) = Round5UiState.Completed(
        session.result, session.resultId, session.repaired.size, session.items.size,
    )

    private fun resolveRepair(questionId: String, leftId: String? = null): RepairProgress? {
        val session = repair ?: return null
        val updated = session.resolved(questionId, leftId)
        repair = updated
        return updated.progress
    }

    private fun respond(pending: Round5UiState, response: () -> Round5UiState) {
        operation?.cancel()
        mutableState.value = pending
        operation = viewModelScope.launch {
            delay(250)
            if (mutableState.value === pending) mutableState.value = response()
        }
    }
}
