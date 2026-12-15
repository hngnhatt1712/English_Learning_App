package com.nhom21.english_learning_app.features.vocabulary

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.*
import com.nhom21.english_learning_app.data.repository.LevelRepository
import com.nhom21.english_learning_app.data.repository.TopicRepository
import com.nhom21.english_learning_app.data.repository.VocabularyQuizRepository
import com.nhom21.english_learning_app.domain.model.*
import com.nhom21.english_learning_app.domain.usecase.GetVocabularyQuizUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitVocabularyQuizUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
internal class VocabularyQuizViewModel @Inject constructor(
    private val levels: LevelRepository,
    private val topics: TopicRepository,
    private val repository: VocabularyQuizRepository,
    private val getQuiz: GetVocabularyQuizUseCase,
    private val submitQuiz: SubmitVocabularyQuizUseCase,
    private val tokens: TokenManager,
) : ViewModel() {
    private val state = MutableStateFlow(VocabularyQuizUiState())
    val uiState = state.asStateFlow()
    private var session: SessionSnapshot? = null
    private var request: Job? = null
    private var epoch = 0L
    private var pendingSubmissionOwner: String? = null

    init {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChangedBy { it?.generation }.collect { owner ->
                request?.cancel(); epoch++
                session = owner
                pendingSubmissionOwner = null
                state.value = VocabularyQuizUiState(ownerGeneration = owner?.generation)
                if (owner != null) loadTopics()
            }
        }
    }

    private suspend fun current(owner: SessionSnapshot, version: Long) =
        epoch == version && tokens.isCurrent(owner)

    fun loadTopics() {
        val old = state.value
        val owner = session ?: return
        if (old.phase != QuizPhase.SETUP || old.loadingTopics || old.starting) return
        state.value = old.copy(loadingTopics = true, error = null, invalidContent = false)
        val version = ++epoch
        request = viewModelScope.launch {
            val levelResult = levels.getLevels()
            if (!current(owner, version)) return@launch
            if (levelResult is ApiResult.Failure) {
                state.update { it.copy(loadingTopics = false, error = levelResult.error) }; return@launch
            }
            val available = mutableListOf<QuizTopic>()
            for (level in (levelResult as ApiResult.Success).data.filter { it.status.accessible() }) {
                val topicResult = topics.getTopics(level.id)
                if (!current(owner, version)) return@launch
                when (topicResult) {
                    is ApiResult.Failure -> {
                        state.update { it.copy(loadingTopics = false, error = topicResult.error) }; return@launch
                    }
                    is ApiResult.Success -> available += topicResult.data.filter { it.status.accessible() }.map { QuizTopic(it, level.name) }
                }
            }
            state.update { it.copy(loadingTopics = false, topics = available.distinctBy { it.topic.id },
                selectedTopicId = it.selectedTopicId?.takeIf { id -> available.any { topic -> topic.topic.id == id } }) }
        }
    }

    fun selectTopic(id: String) {
        state.update { if (it.phase == QuizPhase.SETUP && !it.starting && it.topics.any { topic -> topic.topic.id == id })
            it.copy(selectedTopicId = id, error = null, invalidContent = false) else it }
    }
    fun changeCount(delta: Int) {
        state.update { if (it.phase == QuizPhase.SETUP && !it.starting) it.copy(count = (it.count + delta).coerceIn(5, 20), error = null) else it }
    }

    fun start() {
        val old = state.value
        val owner = session ?: return
        if (old.phase != QuizPhase.SETUP || !old.canStart) return
        val topicId = old.selectedTopicId ?: return
        if (!state.compareAndSet(old, old.copy(starting = true, error = null, invalidContent = false))) return
        val version = ++epoch
        request = viewModelScope.launch {
            if (!current(owner, version)) return@launch
            when (val result = getQuiz(owner, topicId, old.count)) {
                is ApiResult.Failure -> if (current(owner, version)) state.update { it.copy(starting = false, error = result.error) }
                is ApiResult.Success -> {
                    if (!current(owner, version)) return@launch
                    val quiz = result.data
                    val valid = quiz.topicId == topicId && quiz.totalQuestions == old.count && quiz.questions.size == old.count &&
                        quiz.questions.map { it.id }.distinct().size == old.count && quiz.questions.map { it.order } == (1..old.count).toList() &&
                        quiz.questions.all { it.supportedQuizContent() }
                    if (!valid) state.update { it.copy(starting = false, invalidContent = true) }
                    else state.value = old.copy(phase = QuizPhase.PLAYING, questions = quiz.questions, starting = false, error = null,
                        invalidContent = false, keyboard = quiz.questions.first().needsKeyboard())
                }
            }
        }
    }

    fun selectOption(questionId: String, optionId: String) = edit(questionId) { it.copy(optionId = optionId) }
    fun editText(questionId: String, text: String) = edit(questionId) {
        if (it.question?.content is QuestionContent.FillBlank && text.length > 100) it else it.copy(draft = text)
    }
    fun toggleMode(questionId: String) = edit(questionId) {
        if (it.question?.content is QuestionContent.Translate) it.copy(keyboard = !it.keyboard, tokenIds = emptyList(), draft = "") else it
    }
    fun toggleToken(questionId: String, id: String) = edit(questionId) { old ->
        when (val c = old.question?.content) {
            is QuestionContent.FillBlank -> if (id.toIntOrNull()?.let { c.wordBank?.getOrNull(it) } != null)
                old.copy(tokenIds = if (id in old.tokenIds) emptyList() else listOf(id)) else old
            is QuestionContent.Translate -> if (c.tokens.any { it.id == id })
                old.copy(tokenIds = if (id in old.tokenIds) old.tokenIds - id else old.tokenIds + id) else old
            else -> old
        }
    }
    private fun edit(id: String, change: (VocabularyQuizUiState) -> VocabularyQuizUiState) {
        state.update { if (it.editable && it.question?.id == id) change(it).copy(error = null) else it }
    }

    fun check(questionId: String) {
        val old = state.value
        val owner = session ?: return
        val question = old.question ?: return
        val answer = old.answer() ?: return
        if (!old.editable || question.id != questionId) return
        if (!state.compareAndSet(old, old.copy(checking = true, error = null, invalidContent = false))) return
        val version = epoch
        request = viewModelScope.launch {
            if (!current(owner, version)) return@launch
            val result = repository.check(owner, questionId, answer)
            if (!current(owner, version) || state.value.question?.id != questionId) return@launch
            when (result) {
                is ApiResult.Failure -> state.update { it.copy(checking = false, error = result.error) }
                is ApiResult.Success -> if (!question.acceptsQuizFeedback(result.data)) {
                    state.update { it.copy(checking = false, invalidContent = true) }
                } else state.update { it.copy(checking = false, feedback = result.data,
                    answers = it.answers + QuizAnswer(questionId, answer)) }
            }
        }
    }

    fun continueQuiz(questionId: String) {
        val old = state.value
        if (old.phase != QuizPhase.PLAYING || old.checking || old.feedback == null || old.question?.id != questionId) return
        if (old.index + 1 < old.questions.size) {
            val next = old.index + 1
            state.compareAndSet(old, old.copy(index = next, optionId = null, tokenIds = emptyList(), draft = "",
                keyboard = old.questions[next].needsKeyboard(), feedback = null, error = null, invalidContent = false))
        } else submit(old)
    }

    private fun submit(old: VocabularyQuizUiState) {
        val owner = session ?: return
        val topicId = old.selectedTopicId ?: return
        if (old.answers.size != old.questions.size || old.answers.map { it.questionId } != old.questions.map { it.id }) return
        if (!state.compareAndSet(old, old.copy(phase = QuizPhase.SUBMITTING, error = null))) return
        val version = epoch
        request = viewModelScope.launch {
            if (!current(owner, version)) return@launch
            val result = submitQuiz(owner, topicId, old.answers)
            if (!current(owner, version)) return@launch
            when (result) {
                is ApiResult.Failure -> state.update { it.copy(phase = QuizPhase.SUBMIT_FAILED, error = result.error) }
                is ApiResult.Success -> {
                    val receipt = result.data
                    val valid = receipt.kind == QuizKind.VOCABULARY_QUIZ && receipt.quizAttemptId.isNotBlank() &&
                        receipt.totalQuestions == old.answers.size && receipt.correctCount in 0..receipt.totalQuestions &&
                        receipt.scorePercent.isFinite() && receipt.scorePercent in 0.0..100.0 &&
                        receipt.results.map { it.questionId } == old.questions.map { it.id } &&
                        old.questions.zip(receipt.results).all { (q, r) -> q.acceptsQuizFeedback(r) }
                    if (valid) pendingSubmissionOwner = owner.generation
                    state.update { if (valid) it.copy(phase = QuizPhase.RESULT, result = receipt)
                        else it.copy(phase = QuizPhase.SUBMIT_FAILED, invalidContent = true) }
                }
            }
        }
    }

    fun consumeSubmissionNotification(): String? = pendingSubmissionOwner.also {
        pendingSubmissionOwner = null
    }

    fun tryAgain() {
        val old = state.value
        if (old.phase != QuizPhase.RESULT) return
        epoch++
        state.value = VocabularyQuizUiState(ownerGeneration = old.ownerGeneration, topics = old.topics,
            selectedTopicId = old.selectedTopicId, count = old.count)
        loadTopics()
    }

    fun leave() { request?.cancel(); epoch++ }
}

private fun ContentStatus.accessible() = this == ContentStatus.UNLOCKED || this == ContentStatus.COMPLETED
private fun Question.needsKeyboard() = content is QuestionContent.FillBlank && content.wordBank == null
