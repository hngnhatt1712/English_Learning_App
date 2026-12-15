package com.nhom21.english_learning_app.features.lesson

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.navigation.RoundProgressRefresh
import com.nhom21.english_learning_app.core.navigation.LessonFocusTarget
import com.nhom21.english_learning_app.domain.model.Level
import com.nhom21.english_learning_app.domain.model.TopicDetail
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.currentCoroutineContext
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.ui.components.PathNodeState
import com.nhom21.english_learning_app.data.repository.HomeRepository
import com.nhom21.english_learning_app.domain.model.ContentStatus
import com.nhom21.english_learning_app.domain.model.RoundSummary
import com.nhom21.english_learning_app.domain.model.RoundType
import com.nhom21.english_learning_app.domain.model.Topic
import com.nhom21.english_learning_app.domain.usecase.GetLessonUseCase
import com.nhom21.english_learning_app.domain.usecase.GetLevelsUseCase
import com.nhom21.english_learning_app.domain.usecase.GetTopicDetailUseCase
import com.nhom21.english_learning_app.domain.usecase.GetTopicsUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.supervisorScope
import javax.inject.Inject

@HiltViewModel
class LessonViewModel @Inject constructor(
    private val getLevels: GetLevelsUseCase,
    private val getTopics: GetTopicsUseCase,
    private val getTopicDetail: GetTopicDetailUseCase,
    private val getLesson: GetLessonUseCase,
    private val homeRepository: HomeRepository,
    private val savedStateHandle: SavedStateHandle,
) : ViewModel() {
    private val _uiState = MutableStateFlow(LessonUiState())
    val uiState: StateFlow<LessonUiState> = _uiState.asStateFlow()

    private val eventChannel = Channel<LessonEvent>(Channel.BUFFERED)
    val events: Flow<LessonEvent> = eventChannel.receiveAsFlow()

    private val cache = mutableMapOf<String, List<TopicSectionUi>>()
    private val metadata = mutableMapOf<String, Topic>()
    private val dirtyLists = linkedSetOf<String>()
    private val dirtyTopics = linkedSetOf<String>()
    private val pendingDetails = mutableMapOf<String, TopicDetail>()
    private val invalidLevels = mutableSetOf<String>()
    private val seenEvents = linkedSetOf<String>()
    private var levelsDirty = false
    private var pendingSignal = RoundProgressRefresh.decode(savedStateHandle[PENDING_REFRESH])
    private var pendingFocus = LessonFocusTarget.decode(savedStateHandle[PENDING_FOCUS])
    private val seenFocus = mutableSetOf<String>()
    private var refreshBaseline: LessonUiState? = null
    private var loadJob: Job? = null
    private var tooltipJob: Job? = null
    private var generation = 0L
    private var didInitialScroll = false
    private var selectedLevelId: String? = savedStateHandle["lessonSelectedLevel"]

    init { loadInitial() }

    fun onRetry() {
        if (selectedLevelId != null && hasRefreshWork()) runRefresh() else loadInitial()
    }

    /** Legacy messages have no unlock information, so refresh the selected Topic list too. */
    fun refreshRound(roundId: String) = refreshProgress(RoundProgressRefresh.legacy(roundId))

    fun refreshProgress(signal: RoundProgressRefresh) {
        if (!acceptRefresh(signal)) return
        if (selectedLevelId != null) runRefresh()
    }

    private fun acceptRefresh(signal: RoundProgressRefresh): Boolean {
        if (!seenEvents.add(signal.eventId)) return false
        if (seenEvents.size > 64) seenEvents.remove(seenEvents.first())
        pendingSignal = pendingSignal?.merge(signal) ?: signal
        savedStateHandle[PENDING_REFRESH] = pendingSignal?.encode()
        if (selectedLevelId != null) enqueueRefresh(signal)
        return true
    }

    fun openCompletionTarget(target: LessonFocusTarget, refresh: RoundProgressRefresh? = null) {
        if (!seenFocus.add(target.eventId)) return
        pendingFocus = target
        savedStateHandle[PENDING_FOCUS] = target.encode()
        refresh?.let(::acceptRefresh)
        levelsDirty = true
        dirtyLists += target.levelId
        invalidLevels += target.levelId
        if (selectedLevelId != null) {
            runRefresh()
        } else if (loadJob?.isActive != true) {
            loadInitial()
        }
    }

    private fun enqueueRefresh(signal: RoundProgressRefresh) {
        if (refreshBaseline == null) refreshBaseline = _uiState.value
        levelsDirty = true // Level stars change even before Topic completion; never sum them locally.
        val origins = cache.flatMap { (levelId, topics) ->
            topics.filter { topic -> topic.rounds.any { node -> node.roundId?.let { it in signal.roundIds } == true } }
                .map { levelId to it.topicId }
        }
        val known = cache.values.flatten().flatMap { it.rounds }.mapNotNull { it.roundId }.toSet()
        val unknown = signal.roundIds.isEmpty() || signal.roundIds.any { it !in known }
        origins.forEach { (_, topicId) -> dirtyTopics += topicId; pendingDetails.remove(topicId) }
        if (signal.refreshTopics || signal.refreshLevels || unknown) {
            dirtyLists += origins.map { it.first }
            selectedLevelId?.let { dirtyLists += it }
        }
        if (unknown) selectedLevelId?.let { levelId ->
            cache[levelId].orEmpty().filter { !it.isLocked }.forEach {
                dirtyTopics += it.topicId
                pendingDetails.remove(it.topicId)
            }
        }
        if (signal.refreshLevels) invalidLevels += cache.keys.filter { it != selectedLevelId }
    }

    fun refresh() {
        levelsDirty = true
        selectedLevelId?.let { levelId ->
            dirtyLists += levelId
            cache[levelId].orEmpty().filter { !it.isLocked }.forEach { dirtyTopics += it.topicId; pendingDetails.remove(it.topicId) }
            runRefresh()
        } ?: loadInitial()
    }

    fun onLevelSelected(levelId: String) {
        val level = _uiState.value.levels.firstOrNull { it.levelId == levelId } ?: return
        if (level.isLocked) {
            viewModelScope.launch { eventChannel.send(LessonEvent.ShowMessage(R.string.lesson_level_locked)) }
            return
        }
        cancelCompletionFocus()
        if (levelId == selectedLevelId) return
        selectedLevelId = levelId
        savedStateHandle["lessonSelectedLevel"] = levelId
        refreshBaseline = null
        _uiState.update { state -> state.copy(
            levelLabel = level.label, isLevelSwitching = true,
            levels = state.levels.map { it.copy(isSelected = it.levelId == levelId) },
            preview = null, lockedTooltip = null, unlockMotion = null,
        ) }
        if (levelId !in cache || levelId in invalidLevels) dirtyLists += levelId
        else publishTopics(cache.getValue(levelId))
        runRefresh()
    }

    private fun hasRefreshWork() = levelsDirty || dirtyLists.isNotEmpty() || dirtyTopics.isNotEmpty() || pendingFocus != null

    private fun launchLoad(block: suspend (Long) -> Unit) {
        val token = ++generation
        loadJob?.cancel()
        loadJob = viewModelScope.launch { block(token) }
    }

    private suspend fun checkCurrent(token: Long) {
        currentCoroutineContext().ensureActive()
        if (token != generation) throw CancellationException("Superseded Lesson request")
    }

    private companion object {
        const val PENDING_REFRESH = "pendingLessonRefresh"
        const val PENDING_FOCUS = "pendingCompletionFocus"
    }

    fun onTopicSelected(topicId: String) {
        val topic = _uiState.value.topics.firstOrNull { it.topicId == topicId } ?: return
        if (!topic.isLocked) cancelCompletionFocus()
        viewModelScope.launch {
            if (topic.isLocked) eventChannel.send(LessonEvent.ShowMessage(R.string.lesson_topic_locked))
            else eventChannel.send(LessonEvent.ScrollToTopic(topicId))
        }
    }

    private fun cancelCompletionFocus() {
        pendingFocus = null
        savedStateHandle.remove<String>(PENDING_FOCUS)
    }

    fun onRoundClick(roundKey: String) {
        val topic = _uiState.value.topics.firstOrNull { section -> section.rounds.any { it.key == roundKey } } ?: return
        val round = topic.rounds.first { it.key == roundKey }
        if (round.state == PathNodeState.Locked) {
            val hint = round.unlockHint ?: return
            tooltipJob?.cancel()
            _uiState.update { it.copy(lockedTooltip = LockedTooltipUi(roundKey, hint), preview = null) }
            tooltipJob = viewModelScope.launch {
                delay(2_000)
                _uiState.update { state ->
                    if (state.lockedTooltip?.roundKey == roundKey) state.copy(lockedTooltip = null) else state
                }
            }
        } else {
            _uiState.update {
                it.copy(
                    preview = RoundPreviewUi(
                        topicId = topic.topicId,
                        topicName = topic.name,
                        themeKey = topic.themeKey,
                        round = round,
                        bestStars = round.stars,
                        isRetry = round.state == PathNodeState.Completed,
                    ),
                    lockedTooltip = null,
                )
            }
        }
    }

    fun onDismissPreview() = _uiState.update { it.copy(preview = null) }
    fun focusCurrent() {
        viewModelScope.launch { eventChannel.send(LessonEvent.ScrollToCurrent(animated = true)) }
    }

    private fun loadInitial() = launchLoad { token ->
        if (_uiState.value.topics.isEmpty()) _uiState.update { it.copy(phase = LessonPhase.Loading) }
        val (levelsResult, homeResult) = supervisorScope {
            val levels = async { getLevels() }
            val home = async { homeRepository.getHomeData() }
            levels.await() to home.await()
        }
        checkCurrent(token)
        if (levelsResult is ApiResult.Failure) { showGlobalError(levelsResult.error); return@launchLoad }
        if (homeResult is ApiResult.Failure) { showGlobalError(homeResult.error); return@launchLoad }
        if (selectedLevelId == null) selectedLevelId = (homeResult as ApiResult.Success).data.level?.id
        applyLevels((levelsResult as ApiResult.Success).data)
        val levelId = selectedLevelId
        if (levelId == null) {
            _uiState.update { it.copy(phase = LessonPhase.Empty) }
            return@launchLoad
        }
        dirtyLists += levelId
        pendingFocus?.let { dirtyLists += it.levelId }
        pendingSignal?.let(::enqueueRefresh)
        processRefresh(token, animate = false)
    }

    private fun applyLevels(levels: List<Level>) {
        val sorted = levels.distinctBy { it.id }.sortedBy { it.orderIndex }
        val available = sorted.filter { it.status == ContentStatus.UNLOCKED || it.status == ContentStatus.COMPLETED }
        pendingFocus?.levelId?.takeIf { requested -> available.any { it.id == requested } }?.let { requested ->
            if (requested != selectedLevelId) {
                selectedLevelId = requested
                refreshBaseline = null
                _uiState.update { it.copy(preview = null, lockedTooltip = null, unlockMotion = null, isLevelSwitching = true) }
            }
        }
        sorted.forEach { level ->
            val old = _uiState.value.levels.firstOrNull { it.levelId == level.id }
            if (level.id != selectedLevelId && level.id in cache && old != null &&
                (old.stars != level.stars || old.topicsCompleted != level.topicsCompleted ||
                    old.isLocked != (level !in available) || old.isCompleted != (level.status == ContentStatus.COMPLETED))) {
                invalidLevels += level.id
            }
            if (level !in available && level.id in cache) dirtyLists += level.id
        }
        if (available.none { it.id == selectedLevelId }) {
            selectedLevelId = available.firstOrNull()?.id
            selectedLevelId?.let { dirtyLists += it }
            refreshBaseline = null
        }
        savedStateHandle["lessonSelectedLevel"] = selectedLevelId
        _uiState.update { state -> state.copy(
            levels = sorted.map { level -> LevelUi(
                level.id, level.name, level !in available, level.id == selectedLevelId,
                level.topicsCompleted, level.topicsTotal, level.stars, level.maxStars,
                isCompleted = level.status == ContentStatus.COMPLETED,
            ) },
            levelLabel = sorted.firstOrNull { it.id == selectedLevelId }?.name.orEmpty(),
        ) }
    }

    private fun runRefresh() = launchLoad { token -> processRefresh(token, animate = true) }

    /** Each successful unit is checkpointed. Retry runs only the requests still pending. */
    private suspend fun processRefresh(token: Long, animate: Boolean) {
        _uiState.update { it.copy(isRefreshing = true) }
        var failure: ApiFailure? = null
        if (levelsDirty) {
            val levels = getLevels()
            checkCurrent(token)
            when (levels) {
                is ApiResult.Success -> { applyLevels(levels.data); levelsDirty = false }
                is ApiResult.Failure -> failure = levels.error
            }
        }
        for (levelId in dirtyLists.toList()) {
            val result = getTopics(levelId)
            checkCurrent(token)
            when (result) {
                is ApiResult.Failure -> failure = result.error
                is ApiResult.Success -> {
                    applyTopicList(levelId, result.data)
                    dirtyLists.remove(levelId)
                    invalidLevels.remove(levelId)
                }
            }
        }
        for (topicId in dirtyTopics.toList()) {
            val topic = metadata[topicId] ?: continue
            val levelId = cache.entries.firstOrNull { (_, sections) -> sections.any { it.topicId == topicId } }?.key
                ?: continue
            if (topic.status == ContentStatus.LOCKED || topic.status == ContentStatus.UNKNOWN ||
                cache[levelId].orEmpty().none { it.topicId == topicId }) {
                dirtyTopics.remove(topicId)
                pendingDetails.remove(topicId)
                continue
            }
            var detail = pendingDetails[topicId]
            if (detail == null) {
                val response = getTopicDetail(topicId)
                checkCurrent(token)
                if (response is ApiResult.Failure) { failure = response.error; continue }
                detail = (response as ApiResult.Success).data
                pendingDetails[topicId] = detail
            }
            val lessonId = detail.lessons.firstOrNull()?.id
            val rounds = if (lessonId == null) emptyList() else {
                val lesson = getLesson(lessonId)
                checkCurrent(token)
                if (lesson is ApiResult.Failure) { failure = lesson.error; continue }
                (lesson as ApiResult.Success).data.rounds
            }
            val updated = detail.topic.copy(levelId = detail.topic.levelId ?: levelId)
            metadata[topicId] = updated
            val section = updated.toSection(lessonId, themeKey(updated), rounds)
            cache[levelId] = cache[levelId].orEmpty().map { if (it.topicId == topicId) section else it }
            dirtyTopics.remove(topicId)
            pendingDetails.remove(topicId)
        }
        checkCurrent(token)
        val topics = selectedLevelId?.let { cache[it] }
        if (topics != null) publishTopics(topics, animate)
        else if (failure != null) showGlobalError(failure)
        else _uiState.update { it.copy(phase = LessonPhase.Empty, topics = emptyList(), currentTopicId = null, currentRoundKey = null) }
        pendingFocus?.let { focus ->
            val target = cache[focus.levelId].orEmpty().firstOrNull { it.topicId == focus.topicId && !it.isLocked }
            val node = target?.rounds?.firstOrNull { it.state == PathNodeState.Current && it.roundId != null }
                ?: target?.rounds?.firstOrNull { it.state == PathNodeState.Completed && it.roundId != null }
            if (selectedLevelId == focus.levelId && node != null && !levelsDirty &&
                focus.levelId !in dirtyLists && focus.topicId !in dirtyTopics) {
                didInitialScroll = true
                pendingFocus = null
                savedStateHandle.remove<String>(PENDING_FOCUS)
                eventChannel.send(LessonEvent.ScrollToRound(node.key))
            } else {
                if (node == null && focus.topicId !in dirtyTopics) dirtyLists += focus.levelId
                if (_uiState.value.levels.none { it.levelId == focus.levelId && !it.isLocked }) levelsDirty = true
                failure = failure ?: ApiFailure(ApiErrorType.NOT_FOUND, "Lesson target unavailable")
            }
        }
        val pending = hasRefreshWork()
        _uiState.update { it.copy(isRefreshing = false, refreshPending = pending) }
        if (!pending) {
            pendingSignal = null
            savedStateHandle.remove<String>(PENDING_REFRESH)
            refreshBaseline = null
        }
        if (failure != null) eventChannel.send(LessonEvent.RefreshFailed)
    }

    private fun themeKey(topic: Topic): String {
        val levelOrder = _uiState.value.levels.indexOfFirst { it.levelId == topic.levelId }.coerceAtLeast(0) + 1
        return resolvedThemeKey(topic.themeKey, levelOrder, topic.orderIndex ?: 1)
    }

    private fun applyTopicList(levelId: String, topics: List<Topic>) {
        val previous = cache[levelId].orEmpty().associateBy { it.topicId }
        cache[levelId] = topics.distinctBy { it.id }.sortedBy { it.orderIndex ?: Int.MAX_VALUE }.map { topic ->
            val old = previous[topic.id]
            val changed = metadata[topic.id] != topic
            metadata[topic.id] = topic
            val locked = topic.status == ContentStatus.LOCKED || topic.status == ContentStatus.UNKNOWN
            if (locked) topic.toSection(null, themeKey(topic), emptyList())
            else {
                if (old == null || old.isLocked || changed || old.lessonId == null) {
                    dirtyTopics += topic.id
                    pendingDetails.remove(topic.id)
                }
                old ?: topic.toSection(null, themeKey(topic), emptyList()).copy(isLessonLoading = true)
            }
        }
        val retained = cache[levelId].orEmpty().map { it.topicId }.toSet()
        previous.keys.filter { it !in retained }.forEach { dirtyTopics.remove(it); pendingDetails.remove(it); metadata.remove(it) }
    }

    fun claimUnlockMotion(eventId: Long): Boolean {
        val consumed = savedStateHandle.get<Long>("lessonUnlockPlayed") ?: 0L
        if (eventId <= consumed) return false
        savedStateHandle["lessonUnlockPlayed"] = eventId
        return true
    }

    private fun Topic.toSection(lessonId: String?, key: String, roundData: List<RoundSummary>): TopicSectionUi {
        val total = roundsTotal.takeIf { it > 0 } ?: 5
        val nodes = buildRoundNodes(id, status, roundData, total)
        return TopicSectionUi(
            topicId = id,
            lessonId = lessonId,
            name = name,
            orderIndex = orderIndex ?: 1,
            themeKey = key,
            isLocked = status == ContentStatus.LOCKED || status == ContentStatus.UNKNOWN,
            isCompleted = status == ContentStatus.COMPLETED,
            roundsCompleted = roundsCompleted.coerceIn(0, total),
            roundsTotal = total,
            stars = stars.coerceIn(0, maxStars.coerceAtLeast(total * 3)),
            maxStars = maxStars.takeIf { it > 0 } ?: total * 3,
            progressPercent = progressPercent.toInt().coerceIn(0, 100),
            rounds = nodes,
            isLessonLoading = false,
        )
    }

    private fun publishTopics(topics: List<TopicSectionUi>, animate: Boolean = false) {
        val currentTopic = topics.firstOrNull { !it.isLocked && !it.isCompleted }
        val currentRound = currentTopic?.rounds?.firstOrNull { it.state == PathNodeState.Current }
        val before = refreshBaseline ?: _uiState.value
        val sameLevel = before.levels.firstOrNull { it.isSelected }?.levelId == selectedLevelId
        val nextId = (savedStateHandle.get<Long>("lessonUnlockSequence") ?: 0L) + 1
        val motion = if (animate && sameLevel) detectLessonUnlock(before, topics, currentRound?.key, nextId) else null
        if (motion != null) {
            savedStateHandle["lessonUnlockSequence"] = nextId
            refreshBaseline = null
        }
        _uiState.update {
            val preview = it.preview?.let { previous ->
                val topic = topics.firstOrNull { topic -> topic.topicId == previous.topicId } ?: return@let null
                val round = topic.rounds.firstOrNull { round -> round.key == previous.round.key }
                    ?.takeIf { round -> round.state != PathNodeState.Locked } ?: return@let null
                previous.copy(topicName = topic.name, themeKey = topic.themeKey, round = round,
                    bestStars = round.stars, isRetry = round.state == PathNodeState.Completed)
            }
            it.copy(
                phase = if (topics.isEmpty()) LessonPhase.Empty else LessonPhase.Content,
                error = null,
                topics = topics,
                isLevelSwitching = false,
                currentTopicId = currentTopic?.topicId,
                currentRoundKey = currentRound?.key,
                preview = preview,
                unlockMotion = motion ?: it.unlockMotion,
            )
        }
        if (!didInitialScroll && currentRound != null && pendingFocus == null) {
            didInitialScroll = true
            viewModelScope.launch { eventChannel.send(LessonEvent.ScrollToCurrent(animated = false)) }
        }
    }

    private fun showGlobalError(error: ApiFailure) {
        val mapped = when (error.type) {
            ApiErrorType.NETWORK -> LessonError.Network
            ApiErrorType.INTERNAL_ERROR -> LessonError.Server
            else -> LessonError.Unknown
        }
        _uiState.update { it.copy(phase = LessonPhase.Error, error = mapped, isLevelSwitching = false) }
    }
}

private val officialThemeKeys = listOf(
    listOf("family", "daily", "food"),
    listOf("travel", "work", "health"),
    listOf("entertainment", "tech", "environment"),
)

private fun resolvedThemeKey(raw: String, levelOrder: Int, topicOrder: Int): String {
    val normalized = raw.trim().lowercase()
    val known = officialThemeKeys.flatten()
    if (normalized in known) return normalized
    return officialThemeKeys.getOrNull(levelOrder - 1)?.getOrNull(topicOrder - 1) ?: "default"
}

fun buildRoundNodes(
    topicId: String,
    topicStatus: ContentStatus,
    rounds: List<RoundSummary>,
    roundsTotal: Int,
): List<RoundNodeUi> {
    val total = roundsTotal.coerceAtLeast(1)
    val byIndex = rounds.associateBy { it.roundNumber }
    return (1..total).map { index ->
        val round = byIndex[index]
        val state = when (round?.status) {
            ContentStatus.COMPLETED -> PathNodeState.Completed
            ContentStatus.UNLOCKED -> PathNodeState.Current
            ContentStatus.LOCKED, ContentStatus.UNKNOWN -> PathNodeState.Locked
            null -> when (topicStatus) {
                ContentStatus.COMPLETED -> PathNodeState.Completed
                ContentStatus.UNLOCKED -> if (index == 1) PathNodeState.Current else PathNodeState.Locked
                ContentStatus.LOCKED, ContentStatus.UNKNOWN -> PathNodeState.Locked
            }
        }
        RoundNodeUi(
            key = topicId + "-r" + index,
            roundId = round?.id,
            index = index,
            kind = round?.type.toRoundKind(index),
            state = state,
            stars = round?.stars?.coerceIn(0, 3) ?: 0,
            isChest = index == total,
            unlockHint = if (state != PathNodeState.Locked) null
                else if (index > 1) UnlockHint.PreviousRound(index - 1) else UnlockHint.PreviousTopic,
            bestScorePercent = round?.bestScorePercent,
            attempts = round?.attempts ?: 0,
        )
    }
}

private fun RoundType?.toRoundKind(index: Int): RoundKind = when (this) {
    RoundType.LEARN -> RoundKind.LEARN
    RoundType.RECOGNITION -> RoundKind.RECOGNITION
    RoundType.MATCHING -> RoundKind.MATCHING
    RoundType.APPLICATION -> RoundKind.APPLICATION
    RoundType.REVIEW -> RoundKind.FINAL_REVIEW
    RoundType.UNKNOWN, null -> when (index) {
        1 -> RoundKind.LEARN
        2 -> RoundKind.RECOGNITION
        3 -> RoundKind.MATCHING
        4 -> RoundKind.APPLICATION
        else -> RoundKind.FINAL_REVIEW
    }
}
