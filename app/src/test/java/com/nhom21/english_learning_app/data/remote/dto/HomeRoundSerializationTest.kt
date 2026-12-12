package com.nhom21.english_learning_app.data.remote.dto

import com.nhom21.english_learning_app.MainDispatcherRule
import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.NetworkModule
import com.nhom21.english_learning_app.data.repository.HomeRepository
import com.nhom21.english_learning_app.features.home.HomeViewModel
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test

class HomeRoundSerializationTest {
    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    private val json = NetworkModule.provideJson()

    @Test
    fun currentRoundUsesContractObject() {
        val round = """{"id":"05868c6c-eb17-532c-8b2e-20f381902cdc","roundNumber":1,"type":"learn"}"""
        assertEquals(HomeRoundDto("05868c6c-eb17-532c-8b2e-20f381902cdc", 1, "learn"), decode(round))
    }

    @Test
    fun currentTopicCanHaveNoRound() {
        assertNull(decode("null"))
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    @Test
    fun returningHomeAfterFourCompletedRoundsShowsEightyPercent() = runTest {
        var home = decodeHome("""{"id":"round-1","roundNumber":1,"type":"learn"}""")
        val viewModel = HomeViewModel(object : HomeRepository {
            override suspend fun getHomeData() = ApiResult.Success(home)
        })
        advanceUntilIdle()
        assertEquals(0f, viewModel.uiState.value.progressPercent, 0f)

        home = decodeHome("""{"id":"round-5","roundNumber":5,"type":"review"}""")
        viewModel.markRoundProgressDirty()
        viewModel.onResume()
        advanceUntilIdle()

        val state = viewModel.uiState.value
        assertEquals(5, state.currentRound)
        assertEquals(5, state.totalRounds)
        assertEquals(0.8f, state.progressPercent, 0f)
    }

    private fun decode(roundJson: String): HomeRoundDto? =
        requireNotNull(decodeHome(roundJson).currentTopic).round

    private fun decodeHome(roundJson: String): HomeDataDto {
        val response = json.decodeFromString<ApiResponse<HomeDataDto>>(
            """{"status":true,"message":"OK","data":{"currentTopic":{"id":"topic","round":$roundJson}},"error":null}"""
        )
        return requireNotNull(response.data)
    }
}
