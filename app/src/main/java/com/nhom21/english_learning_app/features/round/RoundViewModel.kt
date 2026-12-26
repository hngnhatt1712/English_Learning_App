package com.nhom21.english_learning_app.features.round

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import androidx.navigation.toRoute
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.datastore.UserPreferences
import com.nhom21.english_learning_app.core.navigation.LearnRound
import com.nhom21.english_learning_app.core.navigation.RoundProgressRefresh
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.ui.components.VocabularyAudioState
import com.nhom21.english_learning_app.data.repository.HomeRepository
import com.nhom21.english_learning_app.features.review.RoundCompletionSource
import com.nhom21.english_learning_app.features.review.RepositoryRoundCompletionSource
import com.nhom21.english_learning_app.features.review.RoundCompletionController
import com.nhom21.english_learning_app.features.review.RoundCompletionState
import com.nhom21.english_learning_app.features.review.CompletionPage
import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.MatchingPair
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.RoundAnswer
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.RoundType
import com.nhom21.english_learning_app.domain.model.TranslationDirection
import com.nhom21.english_learning_app.domain.model.Vocabulary
import com.nhom21.english_learning_app.domain.model.VocabularyAction
import com.nhom21.english_learning_app.domain.model.VocabularyStatus
import com.nhom21.english_learning_app.domain.usecase.CheckAnswerUseCase
import com.nhom21.english_learning_app.domain.usecase.GetRoundUseCase
import com.nhom21.english_learning_app.domain.usecase.SubmitRoundUseCase
import com.nhom21.english_learning_app.domain.usecase.SwipeVocabularyUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import java.io.IOException
import javax.inject.Inject
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch

@HiltViewModel
class RoundViewModel internal constructor(
    private val roundId: String,
    private val getRound: GetRoundUseCase,
    private val submitRound: SubmitRoundUseCase,
    private val swipeVocabulary: SwipeVocabularyUseCase,
    private val checkAnswer: CheckAnswerUseCase,
    private val preferences: DataStore<Preferences>,
    private val expectsFinalReview: Boolean = false,
    private val homeRepository: HomeRepository? = null,
    completionSource: RoundCompletionSource? = null,
) : ViewModel() {
    @Inject
    constructor(
        savedStateHandle: SavedStateHandle,
        getRound: GetRoundUseCase,
        submitRound: SubmitRoundUseCase,
        swipeVocabulary: SwipeVocabularyUseCase,
        checkAnswer: CheckAnswerUseCase,
        preferences: DataStore<Preferences>,
        homeRepository: HomeRepository,
        completionSource: RepositoryRoundCompletionSource,
    ) : this(
        savedStateHandle.toRoute<LearnRound>().roundId,
        getRound,
        submitRound,
        swipeVocabulary,
        checkAnswer,
        preferences,
        savedStateHandle.toRoute<LearnRound>().isFinalReview,
        homeRepository,
        completionSource,
    )

    private val mutableState = MutableStateFlow<RoundUiState>(Round1UiState.Loading)
    val uiState = mutableState.asStateFlow()
    private val mutableReplay = MutableStateFlow(RoundReplayState())
    internal val replayState = mutableReplay.asStateFlow()
    private var loadRequest: Job? = null
    private var loadGeneration = 0L

    internal fun dismissReplayError() { mutableReplay.value = RoundReplayState() }

    internal fun cancelReplay() {
        loadGeneration++
        loadRequest?.cancel()
        loading = false
        mutableReplay.value = RoundReplayState()
    }
    private val mutableProgressRefresh = MutableStateFlow<RoundProgressRefresh?>(null)
    val progressRefresh = mutableProgressRefresh.asStateFlow()
    private val mutableFlashcardChanges = MutableStateFlow(0L)
    val flashcardChanges = mutableFlashcardChanges.asStateFlow()
    private var notifiedProgressId: String? = null
    private var notifiedFlashcardVersion = 0L
    private val completionController = completionSource?.let { RoundCompletionController(viewModelScope, it) }
    internal val completionState = completionController?.state ?: MutableStateFlow(RoundCompletionState()).asStateFlow()
    private var reviewLessonId: String? = null

    internal fun retryCompletion(id: Long) = completionController?.retryData(id)
    internal fun advanceCompletion(id: Long, page: CompletionPage) = completionController?.advance(id, page)
    internal fun hasCompletion(id: Long) = completionController?.hasMilestone(id) == true
    internal fun claimCompletionEffect(id: Long, page: CompletionPage) = completionController?.claimEffect(id, page) == true
    internal fun openCompletionTopic(id: Long) = completionController?.openNextTopic(id)
    internal fun openCompletionLevel(id: Long) = completionController?.openNextLevel(id)
    internal fun claimCompletionNavigation(eventId: String) = completionController?.claimNavigation(eventId) == true

    internal fun consumeProgressRefresh(): RoundProgressRefresh? {
        val latest = mutableProgressRefresh.value ?: return null
        if (notifiedProgressId == latest.eventId) return null
        notifiedProgressId = latest.eventId
        return latest
    }

    internal fun consumeFlashcardChanges(): Boolean {
        val latest = mutableFlashcardChanges.value
        if (latest == notifiedFlashcardVersion) return false
        notifiedFlashcardVersion = latest
        return true
    }

    private fun recordProgressRefresh(result: RoundResult) {
        val next = RoundProgressRefresh.from(result)
        mutableProgressRefresh.value = mutableProgressRefresh.value?.merge(next) ?: next
    }

    private data class Action(val wordId: String, val value: VocabularyAction, val undoId: Long? = null)
    private data class Notice(val feedback: Round1Feedback, val action: Action? = null)

    // The deck controls presentation. Only repository responses update the stored vocabulary snapshot.
    private val words = mutableMapOf<String, Vocabulary>()
    private val deck = ArrayDeque<String>()
    private val pending = ArrayDeque<Action>()
    private val notices = ArrayDeque<Notice>()
    private var nextNoticeId = 0L
    private var noticeTimer: Job? = null
    private var syncing = false
    private var loading = false
    private var finishRequested = false
    private var submitting = false
    private var recoveringIncomplete = false
    private var syncError: ApiErrorType? = null
    private var submitError: ApiErrorType? = null
    // Units the server graded correct on the first try of this run. Provisional stars only; submit decides.
    private val correctUnits = mutableSetOf<RepairItemId>()
    private var scoringUnits = 0
    private val runStars get() = provisionalStars(correctUnits.size, scoringUnits)
    private var resultSequence = 0L

    private var recognitionQuestions = emptyList<Round2Question>()
    private var recognitionRequest: Job? = null
    private var loadedQuestions = emptyList<Question>()
    private var repairSession: RoundRepairSession? = null
    private var isFinalReview = expectsFinalReview
    // Route-level refresh survives replay, which replaces the repair session.
    internal var hasSubmittedReview: Boolean = false
        private set
    private var reviewLeaving = false
    private var reviewStreakRequest: Job? = null
    private var reviewStreakCandidate: Int? = null
    private var reviewStreakCaptured = false
    private var reviewPreviousStreak: Int? = null
    private var applicationQuestions = emptyList<Question>()
    private var applicationRequest: Job? = null
    private val answers = linkedMapOf<String, RoundAnswer>()
    private var matchingQuestions = emptyList<MatchingQuestion>()
    private var matchingScoringUnits = 0
    private var matchingRequest: Job? = null
    private var matchingFeedbackId = 0L
    private var matchingNoticeId = 0L

    init {
        load()
    }

    suspend fun claimSwipeDemo(): Boolean {
        var firstTime = false
        val key = UserPreferences.KEY_ROUND1_SWIPE_DEMO_SEEN
        try {
            preferences.edit {
                if (it[key] != true) {
                    it[key] = true
                    firstTime = true
                }
            }
        } catch (_: IOException) {
            return false
        }
        return firstTime
    }

    fun swipe(wordId: String, swipe: Round1Action) {
        if (mutableState.value !is Round1UiState.Learning || deck.firstOrNull() != wordId) return
        val value = if (swipe == Round1Action.Skip) VocabularyAction.SKIP else VocabularyAction.FLASHCARD
        val id = ++nextNoticeId
        val action = Action(wordId, value, undoId = id)
        val label = when {
            value == VocabularyAction.SKIP -> R.string.round_skip
            words.getValue(wordId).isInFlashcard -> R.string.round_added
            else -> R.string.round_feedback_add_pending
        }
        deck.removeFirst()
        pending.addLast(action)
        addNotice(Notice(Round1Feedback(id, label, canUndo = true), action))
        publish()
        sync()
    }

    fun undo(id: Long) {
        if (submitting || loading) return
        val notice = notices.firstOrNull()?.takeIf { it.feedback.id == id } ?: return
        val original = notice.action ?: return
        val opposite = if (original.value == VocabularyAction.SKIP) VocabularyAction.FLASHCARD
            else VocabularyAction.SKIP
        finishRequested = false
        pending.addLast(Action(original.wordId, opposite))
        deck.addFirst(original.wordId)
        dismissNotice()
        publish()
        sync()
    }

    fun retry() {
        if (loading || reviewLeaving) return
        when (val state = mutableState.value) {
            is Round5UiState.Submitting -> {
                if (state.error != null) submitReview()
            }
            is Round5UiState.Error -> load()
            is Round5UiState.Completed -> load()
            is Round2UiState.Submitting -> {
                if (state.error != null) submitRecognition()
            }
            is Round3UiState.Submitting -> {
                if (state.error != null) submitMatching()
            }
            is Round3UiState.Completed -> load()
            is Round4UiState.Submitting -> {
                if (state.error != null) submitApplication()
            }
            is Round4UiState.Completed, is Round4UiState.Message -> load()
            is Round2UiState.Completed, is Round2UiState.Message, is Round1UiState.Completed, Round1UiState.Error -> load()
            is Round1UiState.Learning, is Round1UiState.Finishing -> {
                syncError = null
                publish()
                sync()
            }
            else -> Unit
        }
    }

    fun finish() {
        if (mutableState.value !is Round1UiState.Finishing || finishRequested || submitting) return
        finishRequested = true
        syncError = null
        submitError = null
        publish()
        sync()
        submitWhenReady()
    }

    private fun load() {
        if (loading || reviewLeaving) return
        val previous = mutableState.value.takeIf {
            it is Round1UiState.Completed || it is Round2UiState.Completed ||
                it is Round3UiState.Completed || it is Round4UiState.Completed || it is Round5UiState.Completed
        }
        val generation = ++loadGeneration
        loading = true
        if (previous == null) mutableState.value = Round1UiState.Loading
        else mutableReplay.value = RoundReplayState(loading = true)
        loadRequest = viewModelScope.launch {
            val result = getRound(roundId)
            ensureActive()
            if (generation != loadGeneration || reviewLeaving) return@launch
            loading = false
            if (result is ApiResult.Failure && previous != null) {
                mutableReplay.value = RoundReplayState(error = result.error.type)
                return@launch
            }
            mutableReplay.value = RoundReplayState()
            when (result) {
                is ApiResult.Success -> {
                    resetRun()
                    val round = result.data.round
                    scoringUnits = round.totalQuestions
                    val questions = result.data.questions
                    loadedQuestions = questions
                    repairSession = null
                    if (expectsFinalReview && round.type != RoundType.REVIEW) {
                        mutableState.value = Round5UiState.Error(RoundMessage.Unsupported)
                        return@launch
                    }
                    isFinalReview = round.type == RoundType.REVIEW
                    if (isFinalReview) {
                        reviewLessonId = round.lessonId
                        startReview(questions)
                        return@launch
                    }
                    if (questions.any { it.content is QuestionContent.Unknown }) {
                        mutableState.value = Round2UiState.Message(RoundMessage.UpdateRequired)
                        return@launch
                    }
                    when (round.type) {
                        RoundType.RECOGNITION -> {
                            startRecognition(questions)
                            return@launch
                        }
                        RoundType.MATCHING -> {
                            startMatching(questions, round.totalQuestions)
                            return@launch
                        }
                        RoundType.APPLICATION -> {
                            startApplication(questions)
                            return@launch
                        }
                        RoundType.LEARN -> Unit
                        else -> {
                            mutableState.value = Round2UiState.Message(RoundMessage.Unsupported)
                            return@launch
                        }
                    }
                    val vocabularies = result.data.questions.sortedBy { it.order }
                        .mapNotNull { (it.content as? QuestionContent.LearnCard)?.vocabulary }
                    words.clear()
                    words.putAll(vocabularies.associateBy { it.id })
                    deck.clear()
                    deck.addAll(words.values.filter { !recoveringIncomplete ||
                        it.status == VocabularyStatus.NEW || it.status == VocabularyStatus.UNKNOWN
                    }.map { it.id })
                    if (recoveringIncomplete && deck.isEmpty()) submitError = ApiErrorType.ROUND_INCOMPLETE
                    recoveringIncomplete = false
                    publish()
                }
                is ApiResult.Failure -> mutableState.value = if (result.error.type == ApiErrorType.ROUND_LOCKED) {
                    Round1UiState.Locked
                } else Round1UiState.Error
            }
        }
    }

    /** Commit the new run only after GET succeeds. Progress refresh belongs to the route, not the run. */
    private fun resetRun() {
        recognitionRequest?.cancel()
        applicationRequest?.cancel()
        matchingRequest?.cancel()
        reviewStreakRequest?.cancel()
        completionController?.reset()
        clearNotices()
        pending.clear()
        answers.clear()
        correctUnits.clear()
        repairSession = null
        recognitionQuestions = emptyList()
        applicationQuestions = emptyList()
        matchingQuestions = emptyList()
        matchingScoringUnits = 0
        finishRequested = false
        submitting = false
        syncing = false
        syncError = null
        submitError = null
        reviewStreakCandidate = null
        reviewPreviousStreak = null
        reviewStreakCaptured = false
    }

    private fun startReview(questions: List<Question>) {
        val error = when {
            questions.isEmpty() -> RoundMessage.Empty
            questions.any { it.content is QuestionContent.Unknown } -> RoundMessage.UpdateRequired
            questions.any { it.content is QuestionContent.LearnCard } -> RoundMessage.Unsupported
            questions.distinctBy { it.id }.size != questions.size -> RoundMessage.InvalidContent
            questions.any { !it.isValidReviewQuestion() } -> RoundMessage.InvalidContent
            else -> null
        }
        if (error != null) {
            mutableState.value = Round5UiState.Error(error)
            return
        }
        loadedQuestions = questions.sortedBy { it.order }
        answers.clear()
        prepareReviewStreak()
        mutableState.value = reviewQuestion(0)
    }

    private fun prepareReviewStreak() {
        reviewStreakRequest?.cancel()
        reviewStreakCandidate = null
        reviewPreviousStreak = null
        reviewStreakCaptured = false
        val repository = homeRepository ?: return
        // Authenticated, uncached Home read for this run. Animation data never blocks submit.
        reviewStreakRequest = viewModelScope.launch {
            try {
                val response = repository.getHomeData()
                ensureActive()
                if (!reviewStreakCaptured && response is ApiResult.Success) {
                    reviewStreakCandidate = response.data.streak?.current?.takeIf { it >= 0 }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: IOException) {
                // A missing baseline only disables count-up.
            }
        }
    }

    internal fun leaveReview(): Boolean {
        if (reviewLeaving) return false
        reviewLeaving = true
        completionController?.reset()
        reviewStreakRequest?.cancel()
        recognitionRequest?.cancel()
        matchingRequest?.cancel()
        applicationRequest?.cancel()
        mutableState.value = Round5UiState.Exited
        return true
    }

    private fun Question.isValidReviewQuestion(): Boolean = when (val content = content) {
        is QuestionContent.MultipleChoice, is QuestionContent.PictureChoice ->
            recognitionQuestion().options.let { it.isNotEmpty() && it.distinctBy(Round2Option::id).size == it.size }
        is QuestionContent.Matching -> content.left.isNotEmpty() &&
            content.left.size == content.right.size &&
            content.left.distinctBy { it.id }.size == content.left.size &&
            content.right.distinctBy { it.id }.size == content.right.size
        else -> isValidApplicationQuestion()
    }

    private fun reviewQuestion(index: Int): RoundUiState {
        val question = loadedQuestions[index]
        val number = index + 1
        val total = loadedQuestions.size
        return when (val content = question.content) {
            is QuestionContent.MultipleChoice, is QuestionContent.PictureChoice ->
                Round2UiState.Question(question.recognitionQuestion(), number, total, runStars = runStars)
            is QuestionContent.Matching -> Round3UiState.Question(
                question = MatchingQuestion(question.id, question.prompt, content.left, content.right),
                number = number,
                questionCount = total,
                totalQuestions = total,
                runStars = runStars,
            )
            else -> Round4UiState.Question(question, number, total, runStars = runStars)
        }
    }

    private fun nextReviewQuestion(nextIndex: Int) {
        if (nextIndex < loadedQuestions.size) mutableState.value = reviewQuestion(nextIndex)
        else submitReview()
    }

    private fun submitReview() {
        val state = mutableState.value
        if (state is Round5UiState.Submitting && state.error == null) return
        val payload = loadedQuestions.mapNotNull { answers[it.id] }
        if (payload.isEmpty() || payload.size != loadedQuestions.size) {
            mutableState.value = Round5UiState.Error(RoundMessage.InvalidContent)
            return
        }
        if (!reviewStreakCaptured) {
            reviewPreviousStreak = reviewStreakCandidate
            reviewStreakCaptured = true
            reviewStreakRequest?.cancel()
        }
        val pending = Round5UiState.Submitting()
        mutableState.value = pending
        viewModelScope.launch {
            try {
                val response = submitRound(roundId, payload)
                ensureActive()
                if (mutableState.value !== pending) return@launch
                mutableState.value = when (response) {
                    is ApiResult.Success -> if (response.data.roundId == roundId) {
                        submissionResult(response.data, RoundType.REVIEW)
                    } else Round5UiState.Submitting(ApiErrorType.UNKNOWN)
                    is ApiResult.Failure -> if (response.error.type == ApiErrorType.ROUND_LOCKED) {
                        Round5UiState.Locked
                    } else Round5UiState.Submitting(response.error.type)
                }
            } catch (cancelled: CancellationException) {
                if (mutableState.value === pending) {
                    mutableState.value = Round5UiState.Submitting(ApiErrorType.NETWORK)
                }
                throw cancelled
            }
        }
    }

    private fun Question.recognitionQuestion(): Round2Question {
        val (variant, options) = when (val content = content) {
            is QuestionContent.MultipleChoice ->
                Round2Variant.Text to content.options.map { Round2Option(it.id, label = it.text) }
            is QuestionContent.PictureChoice ->
                Round2Variant.Picture to content.options.map { Round2Option(it.id, imageUrl = it.imageUrl) }
            else -> error("Expected a choice question")
        }
        return Round2Question(id, variant, prompt, options, imageUrl = imageUrl, audioUrl = audioUrl)
    }

    private fun startRecognition(questions: List<Question>) {
        answers.clear()
        recognitionQuestions = questions.sortedBy { it.order }.map { question ->
            if (question.content !is QuestionContent.MultipleChoice &&
                question.content !is QuestionContent.PictureChoice
            ) {
                mutableState.value = Round2UiState.Message(RoundMessage.Unsupported)
                return
            }
            val choice = question.recognitionQuestion()
            if (choice.options.isEmpty() || choice.options.distinctBy { it.id }.size != choice.options.size) {
                mutableState.value = Round2UiState.Message(RoundMessage.InvalidContent)
                return
            }
            choice
        }
        mutableState.value = when {
            recognitionQuestions.isEmpty() -> Round2UiState.Message(RoundMessage.Empty)
            recognitionQuestions.distinctBy { it.id }.size != recognitionQuestions.size ->
                Round2UiState.Message(RoundMessage.InvalidContent)
            else -> recognitionQuestion(0)
        }
    }

    private fun recognitionQuestion(index: Int) =
        Round2UiState.Question(
            recognitionQuestions[index], index + 1, recognitionQuestions.size, runStars = runStars
        )

    fun selectOption(questionId: String, optionId: String) {
        val state = editableQuestion(questionId) ?: return
        if (optionId == state.selectedOptionId || state.question.options.none { it.id == optionId }) return
        mutableState.value = state.copy(selectedOptionId = optionId, checkError = null, networkFailures = 0)
    }

    private fun editableQuestion(id: String): Round2UiState.Question? =
        (mutableState.value as? Round2UiState.Question)?.takeIf {
            it.question.id == id && !it.checking && it.feedback == null
        }

    private fun Round2UiState.Question.selectedAnswer(): Answer? = selectedOptionId?.let {
        if (question.variant == Round2Variant.Picture) Answer.PictureChoice(it) else Answer.MultipleChoice(it)
    }

    fun checkOption(questionId: String) {
        val state = editableQuestion(questionId) ?: return
        val answer = state.selectedAnswer() ?: return
        val pendingState = state.copy(checking = true, checkError = null)
        mutableState.value = pendingState
        recognitionRequest = viewModelScope.launch {
            try {
                val response = checkAnswer(questionId, answer)
                ensureActive()
                if (mutableState.value !== pendingState) return@launch
                when (response) {
                    is ApiResult.Success -> {
                        val result = response.data
                        val correctId = when (val correct = result.correctAnswer) {
                            is Answer.MultipleChoice -> correct.optionId.takeIf { answer is Answer.MultipleChoice }
                            is Answer.PictureChoice -> correct.optionId.takeIf { answer is Answer.PictureChoice }
                            else -> null
                        }
                        if (result.questionId != questionId || state.question.options.none { it.id == correctId } ||
                            (state.repair != null && result.pairResults != null)
                        ) {
                            mutableState.value = if (state.repair == null) Round2UiState.Message(RoundMessage.InvalidContent)
                                else state.copy(checkError = ApiErrorType.UNKNOWN)
                            return@launch
                        }
                        if (state.repair == null) {
                            answers[questionId] = RoundAnswer(questionId, answer)
                            if (result.isCorrect) correctUnits += RepairItemId(questionId)
                        }
                        val progress = if (state.repair != null && result.isCorrect) resolveRepair(questionId) else state.repair
                        mutableState.value = state.copy(
                            feedback = Round2Feedback(result.isCorrect, correctId), checkError = null, repair = progress,
                            runStars = if (state.repair == null) runStars else state.runStars, answered = state.number,
                        )
                    }
                    is ApiResult.Failure -> {
                        val type = response.error.type
                        mutableState.value = if (type == ApiErrorType.ROUND_LOCKED && state.repair == null) {
                            Round2UiState.Message(RoundMessage.Locked)
                        } else {
                            state.copy(
                                checkError = type,
                                networkFailures = if (type == ApiErrorType.NETWORK) state.networkFailures + 1 else 0,
                            )
                        }
                    }
                }
            } catch (cancelled: CancellationException) {
                if (mutableState.value === pendingState) mutableState.value = state.copy(
                    checkError = ApiErrorType.NETWORK, networkFailures = state.networkFailures + 1,
                )
                throw cancelled
            }
        }
    }

    fun retryRepairChoice(questionId: String) {
        val state = mutableState.value as? Round2UiState.Question ?: return
        if (state.question.id == questionId && state.repair != null && state.feedback?.isCorrect == false) {
            mutableState.value = state.copy(feedback = null, checkError = null)
        }
    }

    fun nextQuestion(questionId: String) {
        val state = mutableState.value as? Round2UiState.Question ?: return
        if (state.question.id != questionId || state.checking) return
        if (state.repair != null) {
            if (state.feedback?.isCorrect == true) nextRepairQuestion(state.number)
            return
        }
        if (state.feedback == null) {
            if (state.networkFailures < 2 || state.checkError != ApiErrorType.NETWORK) return
            val answer = state.selectedAnswer() ?: return
            answers[questionId] = RoundAnswer(questionId, answer)
        }
        if (isFinalReview) nextReviewQuestion(state.number)
        else if (state.number < state.total) mutableState.value = recognitionQuestion(state.number)
        else submitRecognition()
    }

    private fun submitRecognition() {
        val payload = recognitionQuestions.map { answers.getValue(it.id) }
        val pendingState = Round2UiState.Submitting()
        mutableState.value = pendingState
        recognitionRequest = viewModelScope.launch {
            try {
                val response = submitRound(roundId, payload)
                ensureActive()
                if (mutableState.value !== pendingState) return@launch
                mutableState.value = when (response) {
                    is ApiResult.Success -> if (response.data.roundId == roundId) {
                        submissionResult(response.data, RoundType.RECOGNITION)
                    } else Round2UiState.Submitting(ApiErrorType.UNKNOWN)
                    is ApiResult.Failure -> if (response.error.type == ApiErrorType.ROUND_LOCKED) {
                        Round2UiState.Message(RoundMessage.Locked)
                    } else Round2UiState.Submitting(response.error.type)
                }
            } catch (cancelled: CancellationException) {
                if (mutableState.value === pendingState) mutableState.value = Round2UiState.Submitting(ApiErrorType.NETWORK)
                throw cancelled
            }
        }
    }

    private fun startApplication(questions: List<Question>) {
        if (questions.isEmpty()) {
            mutableState.value = Round4UiState.Message(RoundMessage.Empty)
            return
        }
        val valid = questions.distinctBy { it.id }.size == questions.size &&
            questions.all { it.isValidApplicationQuestion() }
        if (!valid) {
            mutableState.value = Round4UiState.Message(RoundMessage.InvalidContent)
            return
        }
        answers.clear()
        applicationQuestions = questions.sortedBy { it.order }
        mutableState.value = applicationQuestion(0)
    }

    private fun Question.isValidApplicationQuestion(): Boolean = when (val content = content) {
        is QuestionContent.FillBlank -> content.sentence.isNotBlank()
        is QuestionContent.Translate -> content.direction != TranslationDirection.UNKNOWN &&
            content.sourceText.isNotBlank() && content.tokens.isNotEmpty() &&
            content.tokens.distinctBy { it.id }.size == content.tokens.size
        is QuestionContent.SentenceOrder -> content.tokens.isNotEmpty() &&
            content.tokens.distinctBy { it.id }.size == content.tokens.size
        else -> false
    }

    private fun applicationQuestion(index: Int) =
        Round4UiState.Question(applicationQuestions[index], index + 1, applicationQuestions.size, runStars = runStars)

    private fun editableApplication(id: String) =
        (mutableState.value as? Round4UiState.Question)?.takeIf {
            it.question.id == id && !it.checking && it.feedback == null
        }

    fun selectApplicationToken(questionId: String, tokenId: String) {
        val state = editableApplication(questionId) ?: return
        if (state.keyboard || state.tokens.none { it.id == tokenId }) return
        val next = when {
            tokenId in state.selectedIds -> state.selectedIds - tokenId
            state.question.content is QuestionContent.FillBlank -> listOf(tokenId)
            else -> state.selectedIds + tokenId
        }
        mutableState.value = state.copy(selectedIds = next, error = null)
    }

    fun typeApplicationAnswer(questionId: String, text: String) {
        val state = editableApplication(questionId)?.takeIf { it.keyboard } ?: return
        mutableState.value = state.copy(draft = text, error = null)
    }

    fun toggleApplicationKeyboard(questionId: String) {
        val state = editableApplication(questionId) ?: return
        if (state.question.content !is QuestionContent.Translate) return
        mutableState.value = state.copy(keyboard = !state.keyboard, error = null)
    }

    fun checkApplicationAnswer(questionId: String) {
        val state = editableApplication(questionId) ?: return
        val answer = state.answer() ?: return
        val pendingState = state.copy(checking = true, error = null)
        mutableState.value = pendingState
        applicationRequest = viewModelScope.launch {
            try {
                val response = checkAnswer(questionId, answer)
                ensureActive()
                if (mutableState.value !== pendingState) return@launch
                mutableState.value = when (response) {
                    is ApiResult.Success -> {
                        val result = response.data
                        if (result.questionId != questionId || (state.repair != null && !state.acceptsRepairFeedback(result))) {
                            state.copy(error = ApiErrorType.UNKNOWN)
                        } else {
                            // Keep the main answer when the learner practices this question again.
                            if (state.repair == null &&
                                answers.putIfAbsent(questionId, RoundAnswer(questionId, answer)) == null && result.isCorrect
                            ) correctUnits += RepairItemId(questionId)
                            val progress = if (state.repair != null && result.isCorrect) resolveRepair(questionId) else state.repair
                            state.copy(
                                feedback = result, error = null, repair = progress, answered = state.number,
                                runStars = if (state.repair == null) runStars else state.runStars,
                            )
                        }
                    }
                    is ApiResult.Failure -> if (response.error.type == ApiErrorType.ROUND_LOCKED && state.repair == null) {
                        Round4UiState.Message(RoundMessage.Locked)
                    } else {
                        state.copy(error = response.error.type)
                    }
                }
            } catch (cancelled: CancellationException) {
                if (mutableState.value === pendingState) mutableState.value = state.copy(error = ApiErrorType.NETWORK)
                throw cancelled
            }
        }
    }

    fun retryApplicationAnswer(questionId: String) {
        val state = mutableState.value as? Round4UiState.Question ?: return
        if (state.question.id == questionId && state.feedback?.isCorrect == false) {
            mutableState.value = if (state.repair != null) state.copy(feedback = null, error = null)
                else state.copy(draft = "", selectedIds = emptyList(), feedback = null)
        }
    }

    fun nextApplicationQuestion(questionId: String) {
        val state = mutableState.value as? Round4UiState.Question ?: return
        if (state.question.id != questionId || state.feedback == null) return
        if (state.repair != null) {
            if (state.feedback.isCorrect) nextRepairQuestion(state.number)
            return
        }
        if (isFinalReview) nextReviewQuestion(state.number)
        else if (state.number < state.total) mutableState.value = applicationQuestion(state.number)
        else submitApplication()
    }

    private fun submitApplication() {
        val payload = applicationQuestions.map { answers.getValue(it.id) }
        val pendingState = Round4UiState.Submitting()
        mutableState.value = pendingState
        applicationRequest = viewModelScope.launch {
            try {
                val response = submitRound(roundId, payload)
                ensureActive()
                if (mutableState.value !== pendingState) return@launch
                mutableState.value = when (response) {
                    is ApiResult.Success -> if (response.data.roundId == roundId) {
                        submissionResult(response.data, RoundType.APPLICATION)
                    } else {
                        Round4UiState.Submitting(ApiErrorType.UNKNOWN)
                    }
                    is ApiResult.Failure -> if (response.error.type == ApiErrorType.ROUND_LOCKED) {
                        Round4UiState.Message(RoundMessage.Locked)
                    } else {
                        Round4UiState.Submitting(response.error.type)
                    }
                }
            } catch (cancelled: CancellationException) {
                if (mutableState.value === pendingState) mutableState.value = Round4UiState.Submitting(ApiErrorType.NETWORK)
                throw cancelled
            }
        }
    }

    fun leaveApplication() {
        if (mutableState.value !is Round4UiState) return
        mutableState.value = Round4UiState.Exited
        applicationRequest?.cancel()
    }

    private fun startMatching(questions: List<Question>, totalQuestions: Int) {
        if (questions.isEmpty()) {
            mutableState.value = Round2UiState.Message(RoundMessage.Empty)
            return
        }
        if (questions.distinctBy { it.id }.size != questions.size) {
            mutableState.value = Round2UiState.Message(RoundMessage.InvalidContent)
            return
        }
        matchingQuestions = questions.sortedBy { it.order }.map { question ->
            val content = question.content as? QuestionContent.Matching
            if (content == null || content.left.isEmpty() || content.left.size != content.right.size ||
                content.left.distinctBy { it.id }.size != content.left.size ||
                content.right.distinctBy { it.id }.size != content.right.size
            ) {
                mutableState.value = Round2UiState.Message(RoundMessage.InvalidContent)
                return
            }
            MatchingQuestion(question.id, question.prompt, content.left, content.right)
        }
        answers.clear()
        repairSession = null
        matchingScoringUnits = totalQuestions
        mutableState.value = matchingQuestion(0)
    }

    private fun matchingQuestion(index: Int, repair: RoundRepairSession? = null): Round3UiState.Question {
        val target = repair?.questions?.get(index)
        val question = if (target == null) matchingQuestions[index] else {
            val content = target.content as QuestionContent.Matching
            MatchingQuestion(target.id, target.prompt, content.left, content.right)
        }
        return Round3UiState.Question(
            question = question,
            number = index + 1,
            questionCount = repair?.questions?.size ?: matchingQuestions.size,
            totalQuestions = repair?.items?.size ?: matchingScoringUnits,
            runStars = repair?.result?.stars ?: runStars,
            completedPairsBefore = if (repair == null) matchingQuestions.take(index).sumOf { it.left.size }
                else repair.items.count { key -> repair.questions.take(index).any { it.id == key.questionId } },
            isRepair = repair != null,
        )
    }

    fun selectMatchingLeft(questionId: String, leftId: String) {
        val state = editableMatching(questionId) ?: return
        if (state.question.left.none { it.id == leftId } || state.pairs.any { it.leftId == leftId }) return
        selectMatching(state.copy(selectedLeftId = leftId))
    }

    fun selectMatchingRight(questionId: String, rightId: String) {
        val state = editableMatching(questionId) ?: return
        if (state.question.right.none { it.id == rightId } || state.pairs.any { it.rightId == rightId }) return
        selectMatching(state.copy(selectedRightId = rightId))
    }

    private fun editableMatching(questionId: String): Round3UiState.Question? =
        (mutableState.value as? Round3UiState.Question)?.takeIf {
            it.question.id == questionId && it.pendingPair == null && it.feedback?.isCorrect != false
        }

    private fun selectMatching(selection: Round3UiState.Question) {
        val state = selection.copy(feedback = null, checkError = null, notice = null)
        val left = state.selectedLeftId
        val right = state.selectedRightId
        if (left == null || right == null) {
            mutableState.value = state
            return
        }
        val pair = MatchingPair(left, right)
        val pending = state.copy(pendingPair = pair)
        val ready = state.copy(selectedLeftId = null, selectedRightId = null)
        val failedReady = if (state.isRepair || isFinalReview) state else ready
        val questionId = state.question.id
        mutableState.value = pending
        matchingRequest = viewModelScope.launch {
            try {
                val response = checkAnswer(questionId, Answer.MatchingCheck(pair))
                ensureActive()
                if (mutableState.value !== pending) return@launch
                mutableState.value = when (response) {
                    is ApiResult.Success -> {
                        val result = response.data
                        if (result.questionId != questionId || result.correctAnswer != null ||
                            result.explanation != null || result.pairResults != null
                        ) {
                            failedReady.copy(checkError = ApiErrorType.UNKNOWN)
                        } else {
                            if (state.isRepair) {
                                if (result.isCorrect) resolveRepair(questionId, pair.leftId)
                            } else if (result.isCorrect && state.attempts.none { it.leftId == pair.leftId }) {
                                correctUnits += RepairItemId(questionId, pair.leftId)
                            }
                            ready.copy(
                                feedback = MatchingFeedback(++matchingFeedbackId, pair, result.isCorrect),
                                pairs = if (result.isCorrect) state.pairs + pair else state.pairs,
                                attempts = if (state.isRepair) state.attempts else state.attempts + pair,
                                runStars = if (state.isRepair) state.runStars else runStars,
                                notice = if (!result.isCorrect && !state.isRepair) {
                                    MatchingNotice(++matchingNoticeId, MatchingNoticeKind.WrongPair)
                                } else null,
                            )
                        }
                    }
                    is ApiResult.Failure -> if (response.error.type == ApiErrorType.ROUND_LOCKED && !state.isRepair) {
                        Round2UiState.Message(RoundMessage.Locked)
                    } else failedReady.copy(
                        checkError = response.error.type,
                        notice = if (response.error.type == ApiErrorType.NETWORK) {
                            MatchingNotice(++matchingNoticeId, MatchingNoticeKind.Network)
                        } else null,
                    )
                }
            } catch (cancelled: CancellationException) {
                if (mutableState.value === pending) mutableState.value = failedReady.copy(
                    checkError = ApiErrorType.NETWORK,
                    notice = MatchingNotice(++matchingNoticeId, MatchingNoticeKind.Network),
                )
                throw cancelled
            }
        }
    }

    fun retryReviewPair(questionId: String) {
        val state = editableMatching(questionId) ?: return
        if (isFinalReview && state.checkError == ApiErrorType.NETWORK) selectMatching(state)
    }

    fun acknowledgeMatchingFeedback(questionId: String, feedbackId: Long) {
        val state = mutableState.value as? Round3UiState.Question ?: return
        if (state.question.id == questionId && state.feedback?.id == feedbackId) {
            mutableState.value = state.copy(feedback = null)
        }
    }

    internal fun claimMatchingNotice(questionId: String, noticeId: Long): Boolean {
        val state = mutableState.value as? Round3UiState.Question ?: return false
        val notice = state.notice ?: return false
        if (state.question.id != questionId || notice.id != noticeId || notice.consumed) return false
        mutableState.value = state.copy(notice = notice.copy(consumed = true))
        return true
    }

    fun nextMatchingQuestion(questionId: String) {
        val state = editableMatching(questionId) ?: return
        if (!state.canContinue) return
        if (state.isRepair) {
            nextRepairQuestion(state.number)
            return
        }
        answers[questionId] = RoundAnswer(questionId, Answer.Matching(state.pairs, state.attempts))
        if (isFinalReview) nextReviewQuestion(state.number)
        else if (state.number < state.questionCount) mutableState.value = matchingQuestion(state.number)
        else submitMatching()
    }

    private fun submitMatching() {
        val payload = matchingQuestions.map { answers.getValue(it.id) }
        val pending = Round3UiState.Submitting()
        mutableState.value = pending
        matchingRequest = viewModelScope.launch {
            try {
                val response = submitRound(roundId, payload)
                ensureActive()
                if (mutableState.value !== pending) return@launch
                mutableState.value = when (response) {
                    is ApiResult.Success -> if (response.data.roundId == roundId) {
                        matchingSubmissionResult(response.data)
                    } else Round3UiState.Submitting(ApiErrorType.UNKNOWN)
                    is ApiResult.Failure -> if (response.error.type == ApiErrorType.ROUND_LOCKED) {
                        Round2UiState.Message(RoundMessage.Locked)
                    } else Round3UiState.Submitting(response.error.type)
                }
            } catch (cancelled: CancellationException) {
                if (mutableState.value === pending) mutableState.value = Round3UiState.Submitting(ApiErrorType.NETWORK)
                throw cancelled
            }
        }
    }

    private fun matchingSubmissionResult(result: RoundResult): RoundUiState = submissionResult(result, RoundType.MATCHING)

    private fun submissionResult(result: RoundResult, type: RoundType): RoundUiState {
        recordProgressRefresh(result)
        if (type == RoundType.REVIEW) hasSubmittedReview = true
        val resultId = ++resultSequence
        if (type == RoundType.REVIEW) completionController?.prepare(resultId, result, reviewLessonId)
        val session = try {
            buildRepairSession(result, resultId, type, loadedQuestions)
        } catch (_: IllegalArgumentException) {
            RoundRepairSession(result, resultId, type, emptyList(), emptySet(), invalidContent = true)
        }
        repairSession = session
        if (session.invalidContent) return if (type == RoundType.REVIEW) {
            Round5UiState.InvalidRepairContent
        } else RoundRepairUiState.InvalidContent
        if (session.items.isEmpty()) return repairCompletion(session)
        return when (type) {
            RoundType.RECOGNITION -> Round2UiState.RepairIntro(session.items.size)
            RoundType.MATCHING -> Round3UiState.RepairIntro(session.items.size)
            RoundType.APPLICATION -> Round4UiState.RepairIntro(session.items.size)
            RoundType.REVIEW -> Round5UiState.RepairIntro(session.items.size)
            else -> RoundRepairUiState.InvalidContent
        }
    }

    private fun repairCompletion(session: RoundRepairSession): RoundUiState = with(session.result) {
        when (session.type) {
            RoundType.RECOGNITION -> Round2UiState.Completed(
                correctCount, totalQuestions, stars, passed, scorePercent, unlocks, streak,
                session.resultId, this, session.repaired.size, session.items.size,
            )
            RoundType.MATCHING -> Round3UiState.Completed(this, session.resultId, session.repaired.size, session.items.size)
            RoundType.APPLICATION -> Round4UiState.Completed(this, session.resultId, session.repaired.size, session.items.size)
            RoundType.REVIEW -> Round5UiState.Completed(
                this, session.resultId, session.repaired.size, session.items.size, reviewPreviousStreak,
            )
            else -> RoundRepairUiState.InvalidContent
        }
    }

    private fun resolveRepair(questionId: String, leftId: String? = null): RepairProgress? {
        val session = repairSession ?: return null
        val updated = session.resolved(questionId, leftId)
        repairSession = updated
        return updated.progress
    }

    private fun repairQuestion(index: Int): RoundUiState {
        val session = requireNotNull(repairSession)
        val question = session.questions[index]
        return when (val content = question.content) {
            is QuestionContent.MultipleChoice, is QuestionContent.PictureChoice -> {
                Round2UiState.Question(
                    question.recognitionQuestion(),
                    index + 1, session.questions.size, runStars = session.result.stars, repair = session.progress,
                )
            }
            is QuestionContent.Matching -> matchingQuestion(index, session)
            is QuestionContent.FillBlank, is QuestionContent.Translate, is QuestionContent.SentenceOrder ->
                Round4UiState.Question(question, index + 1, session.questions.size, repair = session.progress, runStars = session.result.stars)
            else -> RoundRepairUiState.InvalidContent
        }
    }

    private fun nextRepairQuestion(nextIndex: Int) {
        val session = repairSession ?: return
        if (nextIndex < session.questions.size) mutableState.value = repairQuestion(nextIndex)
        else finishRoundRepair()
    }

    fun startRoundRepair() {
        val session = repairSession ?: return
        val state = mutableState.value
        val ready = state is Round2UiState.RepairIntro || state is Round3UiState.RepairIntro ||
            state is Round4UiState.RepairIntro || state is Round2UiState.Completed ||
            state is Round3UiState.Completed || state is Round4UiState.Completed || state is Round5UiState.RepairIntro
        if (!ready || session.invalidContent || session.items.isEmpty() || session.repaired.size == session.items.size) return
        mutableState.value = session.resumeState ?: repairQuestion(0)
    }

    fun finishRoundRepair() {
        val session = repairSession ?: return
        val resume = when (val state = mutableState.value) {
            is Round2UiState.Question -> if (state.repair != null) state.copy(
                checking = false, checkError = null, feedback = state.feedback?.takeIf { it.isCorrect },
            ) else return
            is Round3UiState.Question -> if (state.isRepair) state.copy(
                selectedLeftId = null, selectedRightId = null, pendingPair = null,
                feedback = null, checkError = null, notice = null,
            ) else return
            is Round4UiState.Question -> if (state.repair != null) state.copy(
                checking = false, error = null, feedback = state.feedback?.takeIf { it.isCorrect },
            ) else return
            is Round2UiState.RepairIntro, is Round3UiState.RepairIntro, is Round4UiState.RepairIntro,
            RoundRepairUiState.InvalidContent, Round5UiState.InvalidRepairContent,
            is Round5UiState.RepairIntro -> null
            else -> return
        }
        repairSession = session.copy(resumeState = resume)
        mutableState.value = repairCompletion(session)
        recognitionRequest?.cancel()
        matchingRequest?.cancel()
        applicationRequest?.cancel()
    }

    fun startMatchingRepair() = startRoundRepair()
    fun finishMatchingRepair() = finishRoundRepair()

    fun leaveRecognition() {
        if (mutableState.value !is Round2UiState) return
        mutableState.value = Round2UiState.Exited
        recognitionRequest?.cancel()
    }

    fun leaveMatching() {
        if (mutableState.value !is Round3UiState) return
        mutableState.value = Round3UiState.Exited
        matchingRequest?.cancel()
    }

    private fun sync() {
        if (syncing || syncError != null || pending.isEmpty()) return
        syncing = true
        viewModelScope.launch {
            while (pending.isNotEmpty()) {
                val action = pending.first()
                when (val result = swipeVocabulary(roundId, action.wordId, action.value)) {
                    is ApiResult.Success -> {
                        val saved = result.data
                        if (saved.vocabularyId != action.wordId) {
                            syncError = ApiErrorType.UNKNOWN
                            break
                        }
                        val previous = words.getValue(action.wordId)
                        words[action.wordId] = previous.copy(status = saved.status, isInFlashcard = saved.isInFlashcard)
                        pending.removeFirst()
                        // Publish only acknowledged writes, including Undo before Round submission.
                        mutableFlashcardChanges.value++
                        if (pending.none { it.wordId == action.wordId }) {
                            if (!previous.isInFlashcard && saved.isInFlashcard && action.value == VocabularyAction.FLASHCARD) {
                                confirmAdd(action.undoId)
                            } else if (action.value == VocabularyAction.SKIP) {
                                if (saved.isInFlashcard) {
                                    confirm(action.undoId, R.string.round_feedback_kept)
                                } else if (action.undoId != null) {
                                    updateNotice(action.undoId, R.string.round_feedback_skipped)
                                }
                            }
                        }
                    }
                    is ApiResult.Failure -> {
                        syncError = result.error.type
                        break
                    }
                }
                publish()
            }
            syncing = false
            if (syncError != null) finishRequested = false
            if (syncError == ApiErrorType.ROUND_LOCKED) {
                clearNotices()
                mutableState.value = Round1UiState.Locked
            } else {
                publish()
                submitWhenReady()
            }
        }
    }

    private fun submitWhenReady() {
        if (!finishRequested || submitting || loading || syncing || pending.isNotEmpty() || deck.isNotEmpty()) return
        submitting = true
        // Finish confirms every swipe, so it closes the Undo windows instead of waiting them out.
        clearNotices()
        publish()
        viewModelScope.launch {
            val result = submitRound(roundId, emptyList())
            submitting = false
            finishRequested = false
            when (result) {
                is ApiResult.Success -> {
                    clearNotices()
                    recordProgressRefresh(result.data)
                    mutableState.value = Round1UiState.Completed(
                        result.data.totalQuestions, result.data.stars, resultId = ++resultSequence, result = result.data,
                    )
                }
                is ApiResult.Failure -> when (result.error.type) {
                    ApiErrorType.ROUND_INCOMPLETE -> {
                        clearNotices()
                        recoveringIncomplete = true
                        load()
                    }
                    ApiErrorType.ROUND_LOCKED -> {
                        clearNotices()
                        mutableState.value = Round1UiState.Locked
                    }
                    else -> {
                        submitError = result.error.type
                        publish()
                    }
                }
            }
        }
    }

    private fun confirmAdd(id: Long?) = confirm(id, R.string.round_feedback_added)

    private fun confirm(id: Long?, label: Int) {
        if (!updateNotice(id, label)) addNotice(Notice(Round1Feedback(++nextNoticeId, label)))
    }

    private fun updateNotice(id: Long?, label: Int): Boolean {
        val index = notices.indexOfFirst { it.feedback.id == id }
        if (index < 0) return false
        val notice = notices[index]
        notices[index] = notice.copy(feedback = notice.feedback.copy(message = label))
        return true
    }

    private fun addNotice(notice: Notice) {
        notices.addLast(notice)
        if (notices.size == 1) startNoticeTimer()
    }

    private fun startNoticeTimer() {
        if (notices.isEmpty()) return
        noticeTimer = viewModelScope.launch {
            delay(3_000)
            noticeTimer = null
            dismissNotice()
            if (!loading && mutableState.value !is Round1UiState.Completed) publish()
        }
    }

    private fun dismissNotice() {
        noticeTimer?.cancel()
        noticeTimer = null
        notices.removeFirst()
        startNoticeTimer()
    }

    private fun clearNotices() {
        noticeTimer?.cancel()
        noticeTimer = null
        notices.clear()
    }

    private fun publish() {
        val feedback = notices.firstOrNull()?.feedback
        // Round 1 scores learned cards: skipping counts, and undo puts the card back in the deck.
        val processed = words.size - deck.size
        val stars = provisionalStars(processed, words.size)
        val word = deck.firstOrNull()?.let(words::getValue)
        mutableState.value = when {
            word != null -> Round1UiState.Learning(
                word = word.toPresentation(),
                remainingCardsBehind = deck.size - 1,
                processedWords = processed,
                totalWords = words.size,
                audio = if (word.audioUrl.isBlank()) VocabularyAudioState.Unavailable else VocabularyAudioState.Ready,
                hasPendingActions = pending.isNotEmpty(),
                feedback = feedback,
                syncError = syncError?.messageId(),
                runStars = stars,
            )
            words.isEmpty() -> Round1UiState.Empty
            else -> Round1UiState.Finishing(
                totalWords = words.size,
                status = when {
                    finishRequested || submitting -> Round1FinishStatus.Saving
                    syncError != null || submitError != null -> Round1FinishStatus.Error
                    else -> Round1FinishStatus.Ready
                },
                feedback = feedback,
                errorMessage = (syncError ?: submitError)?.messageId() ?: R.string.round_error,
                hasPendingActions = pending.isNotEmpty(),
                runStars = stars,
            )
        }
    }

    private fun ApiErrorType.messageId() = when (this) {
        ApiErrorType.NETWORK -> R.string.round_network_error
        ApiErrorType.ROUND_INCOMPLETE -> R.string.round_incomplete_error
        else -> R.string.round_error
    }

    private fun Vocabulary.toPresentation() = Round1Word(
        id, word, partOfSpeech, phonetic, meaning, example, imageUrl, isInFlashcard, audioUrl
    )
}
