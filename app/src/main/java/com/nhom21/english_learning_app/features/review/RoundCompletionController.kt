package com.nhom21.english_learning_app.features.review

import com.nhom21.english_learning_app.core.navigation.LessonFocusTarget
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.domain.model.ContentStatus
import com.nhom21.english_learning_app.domain.model.Level
import com.nhom21.english_learning_app.domain.model.RoundResult
import com.nhom21.english_learning_app.domain.model.Topic
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

internal enum class CompletionPage { Result, Topic, Level }

internal data class RoundCompletionState(
    val resultId: Long? = null,
    val page: CompletionPage = CompletionPage.Result,
    val topicName: String? = null,
    val topicStars: Int? = null,
    val levelName: String? = null,
    val loading: Boolean = false,
    val error: ApiErrorType? = null,
    val navigating: Boolean = false,
    val navigationError: ApiErrorType? = null,
    val canOpenTopic: Boolean = false,
    val canOpenLevel: Boolean = false,
    val destination: LessonFocusTarget? = null,
)

/** One controller per Round ViewModel/user. Supplemental failures never replace the submit result. */
internal class RoundCompletionController(private val scope: CoroutineScope, private val source: RoundCompletionSource) {
    private val mutableState = MutableStateFlow(RoundCompletionState())
    val state = mutableState.asStateFlow()
    private var result: RoundResult? = null
    private var lessonId: String? = null
    private var topicId: String? = null
    private var topic: Topic? = null
    private var levels: List<Level>? = null
    private var generation = 0L
    private var dataJob: Job? = null
    private var navigationJob: Job? = null
    private val effects = mutableSetOf<CompletionPage>()
    private var navigationClaimed = false

    fun reset() {
        generation++
        dataJob?.cancel(); navigationJob?.cancel()
        result = null; lessonId = null; topicId = null; topic = null; levels = null
        effects.clear(); navigationClaimed = false
        mutableState.value = RoundCompletionState()
    }

    fun prepare(id: Long, submitted: RoundResult, originLessonId: String?) {
        reset()
        result = submitted
        lessonId = originLessonId
        mutableState.value = RoundCompletionState(resultId = id)
        if (submitted.unlocks.topicCompleted || submitted.unlocks.nextTopicId != null || levelEvent()) retryData(id)
    }

    private fun levelEvent() = result?.unlocks?.let { it.levelCompleted || !it.nextLevelId.isNullOrBlank() } == true
    private suspend fun current(token: Long) {
        currentCoroutineContext().ensureActive()
        if (generation != token) throw CancellationException("Completion replaced")
    }
    private fun active(id: Long) = result != null && mutableState.value.resultId == id
    private fun accessible(status: ContentStatus) = status == ContentStatus.UNLOCKED || status == ContentStatus.COMPLETED

    fun retryData(id: Long) {
        if (!active(id) || mutableState.value.loading || mutableState.value.navigating) return
        val token = generation
        mutableState.value = mutableState.value.copy(loading = true, error = null)
        dataJob = scope.launch {
            var error: ApiErrorType? = null
            if (topicId == null) {
                val origin = lessonId
                if (origin == null) error = ApiErrorType.NOT_FOUND else {
                    val response = source.lesson(origin)
                    current(token)
                    when (response) {
                        is ApiResult.Failure -> error = response.error.type
                        is ApiResult.Success -> topicId = response.data.lesson.topicId
                    }
                    if (topicId == null && error == null) error = ApiErrorType.NOT_FOUND
                }
            }
            if (topic == null && topicId != null) {
                val response = source.topic(requireNotNull(topicId))
                current(token)
                when (response) {
                    is ApiResult.Failure -> error = response.error.type
                    is ApiResult.Success -> if (response.data.topic.id == topicId && response.data.topic.levelId != null) {
                        topic = response.data.topic
                    } else error = ApiErrorType.UNKNOWN
                }
            }
            topic?.let { mutableState.value = mutableState.value.copy(topicName = it.name, topicStars = it.stars) }
            if (levelEvent() && levels == null) {
                val response = source.levels()
                current(token)
                when (response) {
                    is ApiResult.Failure -> error = response.error.type
                    is ApiResult.Success -> levels = response.data
                }
            }
            current(token)
            val nextId = result?.unlocks?.nextLevelId
            val levelId = nextId ?: topic?.levelId
            val level = levels?.firstOrNull { it.id == levelId }
            if (levelEvent() && levels != null && levelId != null && level == null) {
                levels = null // Retry a missing entry with a fresh GET, rather than caching the miss.
                error = ApiErrorType.NOT_FOUND
            }
            if (nextId != null && level != null && !accessible(level.status)) {
                levels = null
                error = ApiErrorType.LEVEL_LOCKED
            }
            if (levelEvent() && level != null && level.name.isBlank()) {
                levels = null
                error = ApiErrorType.UNKNOWN
            }
            mutableState.value = mutableState.value.copy(
                loading = false, error = error,
                topicName = topic?.name, topicStars = topic?.stars, levelName = level?.name,
                canOpenTopic = topic != null && !result?.unlocks?.nextTopicId.isNullOrBlank(),
                canOpenLevel = nextId != null && level != null && level.name.isNotBlank() && accessible(level.status),
            )
        }
    }

    fun advance(id: Long, from: CompletionPage) {
        if (!active(id) || mutableState.value.page != from || mutableState.value.navigating) return
        val unlocks = requireNotNull(result).unlocks
        mutableState.value = mutableState.value.copy(page = when (mutableState.value.page) {
            CompletionPage.Result -> if (unlocks.topicCompleted) CompletionPage.Topic else if (levelEvent()) CompletionPage.Level else return
            CompletionPage.Topic -> if (levelEvent()) CompletionPage.Level else return
            CompletionPage.Level -> return
        })
    }

    fun hasMilestone(id: Long) = active(id) && (result?.unlocks?.topicCompleted == true || levelEvent())

    fun claimEffect(id: Long, page: CompletionPage): Boolean =
        active(id) && mutableState.value.page == page && effects.add(page)

    fun openNextTopic(id: Long) {
        if (!active(id) || mutableState.value.page != CompletionPage.Topic) return
        val nextId = result?.unlocks?.nextTopicId?.takeIf { it.isNotBlank() } ?: return
        val originLevel = topic?.levelId ?: return
        navigate(id) { token ->
            val response = source.topic(nextId)
            current(token)
            when (response) {
                is ApiResult.Failure -> failNavigation(response.error.type)
                is ApiResult.Success -> {
                    val target = response.data.topic
                    if (target.id != nextId || target.levelId != originLevel || response.data.lessons.isEmpty()) failNavigation(ApiErrorType.NOT_FOUND)
                    else if (!accessible(target.status)) failNavigation(ApiErrorType.TOPIC_LOCKED)
                    else destination(LessonFocusTarget(originLevel, nextId))
                }
            }
        }
    }

    fun openNextLevel(id: Long) {
        if (!active(id) || mutableState.value.page != CompletionPage.Level) return
        val nextId = result?.unlocks?.nextLevelId?.takeIf { it.isNotBlank() } ?: return
        if (!mutableState.value.canOpenLevel) return
        navigate(id) { token ->
            val response = source.topics(nextId)
            current(token)
            if (response is ApiResult.Failure) { failNavigation(response.error.type); return@navigate }
            val topics = (response as ApiResult.Success).data.filter { it.levelId == nextId && accessible(it.status) }.sortedBy { it.orderIndex ?: Int.MAX_VALUE }
            val first = topics.firstOrNull { it.status == ContentStatus.UNLOCKED } ?: topics.firstOrNull()
            if (first == null) { failNavigation(ApiErrorType.TOPIC_LOCKED); return@navigate }
            // Only this explicit CTA writes selectedLevelId. Reads/Back/Topic CTA never select a Level.
            val selected = source.selectLevel(nextId)
            current(token)
            when (selected) {
                is ApiResult.Failure -> failNavigation(selected.error.type)
                is ApiResult.Success -> if (selected.data.level?.id == nextId) destination(LessonFocusTarget(nextId, first.id))
                    else failNavigation(ApiErrorType.UNKNOWN)
            }
        }
    }

    private fun navigate(id: Long, action: suspend (Long) -> Unit) {
        if (!active(id) || mutableState.value.navigating || mutableState.value.destination != null) return
        val token = generation
        mutableState.value = mutableState.value.copy(navigating = true, navigationError = null)
        navigationJob = scope.launch { action(token) }
    }
    private fun failNavigation(error: ApiErrorType) {
        mutableState.value = mutableState.value.copy(navigating = false, navigationError = error)
    }
    private fun destination(target: LessonFocusTarget) {
        mutableState.value = mutableState.value.copy(destination = target)
    }
    fun claimNavigation(eventId: String): Boolean {
        if (result == null || navigationClaimed || mutableState.value.destination?.eventId != eventId) return false
        navigationClaimed = true
        return true
    }
}
