package com.nhom21.english_learning_app.features.flashcard

import android.util.Log
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.MemorySimulation
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import com.nhom21.english_learning_app.domain.model.MemorySimulationLimits
import com.nhom21.english_learning_app.domain.model.SimulatedReviewInput
import com.nhom21.english_learning_app.domain.model.validate
import com.nhom21.english_learning_app.domain.usecase.SimulateMemoryUseCase
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlin.time.Duration.Companion.milliseconds
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

internal enum class MemoryLabScenario(val reviews: List<SimulatedReviewInput>) {
    STEADY(goodReviews(0, 2, 13, 59)),
    FORGETFUL(listOf(
        SimulatedReviewInput(0, FlashcardRating.AGAIN),
        SimulatedReviewInput(0, FlashcardRating.GOOD),
        SimulatedReviewInput(1, FlashcardRating.GOOD),
        SimulatedReviewInput(3, FlashcardRating.AGAIN),
        SimulatedReviewInput(3, FlashcardRating.GOOD),
        SimulatedReviewInput(5, FlashcardRating.GOOD),
    )),
    ABSENT(goodReviews(0, 2, 43)),
    CUSTOM(emptyList()),
}

private fun goodReviews(vararg days: Int) = days.map { SimulatedReviewInput(it, FlashcardRating.GOOD) }

internal data class MemoryLabResult(val input: MemorySimulationInput, val simulation: MemorySimulation)

internal data class MemoryLabUiState(
    val scenario: MemoryLabScenario = MemoryLabScenario.STEADY,
    val input: MemorySimulationInput = MemorySimulationInput(90, scenario.reviews),
    val gap: Int = 0,
    val chosenGap: Boolean = false,
    val pending: Boolean = true,
    val result: MemoryLabResult? = null,
    val error: ApiErrorType? = null,
) {
    val activeResult: MemoryLabResult? get() = result?.takeIf { it.input == input }
    val lastDay: Int get() = input.reviews.lastOrNull()?.day ?: MemorySimulationLimits.DAY.first
    val maxGap: Int get() = MemorySimulationLimits.DAY.last - lastDay
    val nextDay: Int get() = lastDay + gap
    val canAdd: Boolean get() = input.reviews.size < MemorySimulationLimits.REVIEW_COUNT.last
}

@HiltViewModel
internal class MemoryLabViewModel @Inject constructor(
    tokens: TokenManager,
    private val simulate: SimulateMemoryUseCase,
) : FlashcardSessionViewModel(tokens) {
    private val mutable = MutableStateFlow(MemoryLabUiState())
    val uiState = mutable.asStateFlow()

    private val recent = LinkedHashMap<MemorySimulationInput, MemorySimulation>(32, 0.75f, true)
    private var request: Job? = null
    private var requestNumber = 0L

    init {
        observeSession(
            reset = {
                stopRequest()
                recent.clear()
                if (generation > 1) mutable.value = MemoryLabUiState()
            },
            load = { calculate() },
        )
    }

    fun selectScenario(scenario: MemoryLabScenario) {
        if (scenario == mutable.value.scenario) return
        replaceReviews(scenario, scenario.reviews)
    }

    fun restart() {
        val scenario = mutable.value.scenario
        replaceReviews(scenario, scenario.reviews)
    }

    fun changeRetention(percent: Int) {
        val state = mutable.value
        val nextPercent = percent.coerceIn(MemorySimulationLimits.TARGET_RETENTION_PERCENT)
        if (nextPercent == state.input.targetRetentionPercent) return
        mutable.value = state.copy(input = state.input.copy(targetRetentionPercent = nextPercent))
        calculate(debounce = true)
    }

    fun chooseGap(days: Int) {
        val state = mutable.value
        if (state.input.reviews.isEmpty()) return
        mutable.value = state.copy(gap = days.coerceIn(0, state.maxGap), chosenGap = true)
    }

    fun add(rating: FlashcardRating) {
        val state = mutable.value
        if (!state.canAdd) return
        replaceReviews(MemoryLabScenario.CUSTOM, state.input.reviews + SimulatedReviewInput(state.nextDay, rating))
    }

    fun undo() {
        val reviews = mutable.value.input.reviews
        if (reviews.isEmpty()) return
        replaceReviews(MemoryLabScenario.CUSTOM, reviews.dropLast(1))
    }

    fun retry() {
        if (mutable.value.error != null) calculate()
    }

    private fun replaceReviews(scenario: MemoryLabScenario, reviews: List<SimulatedReviewInput>) {
        val state = mutable.value
        mutable.value = state.copy(
            scenario = scenario,
            input = state.input.copy(reviews = reviews),
            gap = 0,
            chosenGap = false,
        )
        calculate()
    }

    private fun stopRequest() {
        requestNumber++
        request?.cancel()
        request = null
    }

    private fun calculate(debounce: Boolean = false) {
        stopRequest()
        val state = mutable.value
        val input = state.input
        if (input.reviews.isEmpty()) {
            mutable.value = state.copy(result = null, pending = false, error = null)
            return
        }
        if (input.validate().isNotEmpty()) {
            mutable.value = state.copy(pending = false, error = ApiErrorType.UNKNOWN)
            return
        }

        recent[input]?.let { simulation ->
            accept(input, simulation)
            return
        }
        mutable.value = state.copy(pending = true, error = null)
        val owner = session ?: return
        val epoch = generation
        val number = requestNumber
        request = viewModelScope.launch {
            if (debounce) delay(250.milliseconds)
            val response = simulate(owner, input)
            if (!current(owner, epoch) || requestNumber != number || mutable.value.input != input) return@launch
            when (response) {
                is ApiResult.Success -> {
                    recent[input] = response.data
                    if (recent.size > 30) recent.remove(recent.keys.first())
                    accept(input, response.data)
                }
                is ApiResult.Failure -> {
                    val error = response.error
                    if (error.httpStatus == 422 || error.type == ApiErrorType.VALIDATION_ERROR) {
                        Log.w("MemoryLab", "Validated simulation input was rejected")
                    }
                    mutable.value = mutable.value.copy(pending = false, error = error.type)
                }
            }
        }
    }

    private fun accept(input: MemorySimulationInput, simulation: MemorySimulation) {
        val state = mutable.value
        val suggestedGap = simulation.fsrsReviews.lastOrNull()?.intervalDays ?: 0
        mutable.value = state.copy(
            result = MemoryLabResult(input, simulation),
            gap = if (state.chosenGap) state.gap else suggestedGap.coerceIn(0, state.maxGap),
            pending = false,
            error = null,
        )
    }
}
