package com.nhom21.english_learning_app.features.profile

import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.data.remote.api.ProfileApi
import com.nhom21.english_learning_app.data.remote.dto.AuthResultDto
import com.nhom21.english_learning_app.data.remote.dto.ForgotPasswordResultDto
import com.nhom21.english_learning_app.data.remote.dto.LoginRequest
import com.nhom21.english_learning_app.data.remote.dto.ProfileDto
import com.nhom21.english_learning_app.data.remote.dto.UpdateProfileRequest
import com.nhom21.english_learning_app.data.remote.dto.UserDto
import com.nhom21.english_learning_app.data.remote.dto.VerifyOtpResultDto
import com.nhom21.english_learning_app.data.repository.AuthRepository
import com.nhom21.english_learning_app.data.repository.ChangePasswordResult
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class ProfileViewModelLogoutTest {
    private val testDispatcher = StandardTestDispatcher()
    private val testScope = kotlinx.coroutines.test.TestScope(testDispatcher)
    private lateinit var authRepository: FakeAuthRepository
    private lateinit var viewModel: ProfileViewModel

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        authRepository = FakeAuthRepository()
        viewModel = ProfileViewModel(FakeProfileApi(), authRepository)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `consecutive logout calls invoke repository and callback once`() = testScope.runTest {
        viewModel.onOpenLogoutDialog()
        var callbackCount = 0

        viewModel.logout { callbackCount++ }
        viewModel.logout { callbackCount++ }
        assertTrue(viewModel.uiState.value.isLoggingOut)
        advanceUntilIdle()

        assertEquals(1, authRepository.logoutCallCount)
        assertEquals(1, callbackCount)
        assertFalse(viewModel.uiState.value.isLoggingOut)
        assertFalse(viewModel.uiState.value.showLogoutDialog)
    }

    @Test
    fun `close request is ignored while logout is running`() = testScope.runTest {
        val gate = CompletableDeferred<Unit>()
        authRepository.logoutAction = { gate.await() }
        viewModel.onOpenLogoutDialog()
        var callbackCount = 0

        viewModel.logout { callbackCount++ }
        testScheduler.runCurrent()
        assertTrue(viewModel.uiState.value.isLoggingOut)
        viewModel.onCloseLogoutDialog()

        assertTrue(viewModel.uiState.value.showLogoutDialog)
        assertEquals(1, authRepository.logoutCallCount)
        assertEquals(0, callbackCount)

        gate.complete(Unit)
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.showLogoutDialog)
        assertFalse(viewModel.uiState.value.isLoggingOut)
        assertEquals(1, callbackCount)
    }

    @Test
    fun `logout completion resets dialog state and invokes callback`() = testScope.runTest {
        viewModel.onOpenLogoutDialog()
        var callbackCount = 0

        viewModel.logout { callbackCount++ }
        advanceUntilIdle()

        assertEquals(1, authRepository.logoutCallCount)
        assertEquals(1, callbackCount)
        assertFalse(viewModel.uiState.value.isLoggingOut)
        assertFalse(viewModel.uiState.value.showLogoutDialog)
    }

    @Test
    fun `unexpected repository error still resets state and navigates once`() = testScope.runTest {
        authRepository.logoutAction = { throw IllegalStateException("unexpected") }
        viewModel.onOpenLogoutDialog()
        var callbackCount = 0

        viewModel.logout { callbackCount++ }
        advanceUntilIdle()

        assertEquals(1, authRepository.logoutCallCount)
        assertEquals(1, callbackCount)
        assertFalse(viewModel.uiState.value.isLoggingOut)
        assertFalse(viewModel.uiState.value.showLogoutDialog)
    }

    @Test
    fun `initial failure has no profile and retry publishes confirmed totals`() = testScope.runTest {
        val api = FakeProfileApi()
        api.loadAction = { throw java.io.IOException("offline") }
        viewModel = ProfileViewModel(api, authRepository)
        advanceUntilIdle()
        assertEquals("", viewModel.uiState.value.userId)
        assertTrue(viewModel.uiState.value.errorMessage != null)

        api.loadAction = { api.fixture.copy(totalStars = 7, maxStars = 60, level = null) }
        viewModel.loadProfile()
        advanceUntilIdle()

        assertEquals(api.fixture.id, viewModel.uiState.value.userId)
        assertEquals(7, viewModel.uiState.value.totalStars)
        assertEquals(60, viewModel.uiState.value.maxStars)
        assertEquals(null, viewModel.uiState.value.errorMessage)
    }

    @Test
    fun `fast retry calls share one in flight request`() = testScope.runTest {
        val api = FakeProfileApi()
        val gate = CompletableDeferred<Unit>()
        var requests = 0
        api.loadAction = {
            requests++
            gate.await()
            api.fixture
        }
        viewModel = ProfileViewModel(api, authRepository)
        testScheduler.runCurrent()
        repeat(3) { viewModel.loadProfile() }
        gate.complete(Unit)
        advanceUntilIdle()

        assertEquals(1, requests)
        assertEquals(api.fixture.id, viewModel.uiState.value.userId)
    }

    @Test
    fun `returning with dirty profile schedules one refresh`() = testScope.runTest {
        val api = FakeProfileApi()
        var requests = 0
        api.loadAction = { api.fixture.copy(currentStreak = ++requests) }
        viewModel = ProfileViewModel(api, authRepository)
        viewModel.onResume(isDirty = false)
        advanceUntilIdle()
        assertEquals(1, requests)

        viewModel.onResume(isDirty = true)
        advanceUntilIdle()
        assertEquals(2, requests)
        assertEquals(2, viewModel.uiState.value.currentStreak)
    }

    @Test
    fun `logout clears the prior profile and drops its late response`() = testScope.runTest {
        val api = FakeProfileApi()
        viewModel = ProfileViewModel(api, authRepository)
        advanceUntilIdle()
        assertEquals(api.fixture.id, viewModel.uiState.value.userId)

        val response = CompletableDeferred<ProfileDto>()
        api.loadAction = { kotlinx.coroutines.withContext(kotlinx.coroutines.NonCancellable) { response.await() } }
        viewModel.loadProfile()
        testScheduler.runCurrent()
        var loggedOut = false
        viewModel.logout { loggedOut = true }
        testScheduler.runCurrent()
        assertTrue(loggedOut)
        assertEquals(ProfileUiState(), viewModel.uiState.value)

        response.complete(api.fixture.copy(currentStreak = 99))
        advanceUntilIdle()
        assertEquals(ProfileUiState(), viewModel.uiState.value)
    }

    @Test
    fun `failed profile fetch retains the confirmed summary until retry`() = testScope.runTest {
        val api = FakeProfileApi()
        viewModel = ProfileViewModel(api, authRepository)
        advanceUntilIdle()
        api.loadAction = { throw java.io.IOException("offline") }
        viewModel.loadProfile()
        advanceUntilIdle()
        assertEquals("tester", viewModel.uiState.value.username)
        assertTrue(viewModel.uiState.value.errorMessage != null)

        api.loadAction = { api.fixture.copy(currentStreak = 4, totalStars = 3) }
        viewModel.loadProfile()
        advanceUntilIdle()
        assertEquals(4, viewModel.uiState.value.currentStreak)
        assertEquals(3, viewModel.uiState.value.totalStars)
        assertEquals(null, viewModel.uiState.value.errorMessage)
    }

    @Test
    fun `failed username write retains previously confirmed name and does not invalidate home`() = testScope.runTest {
        val api = FakeProfileApi()
        api.saveAction = { throw java.io.IOException("offline") }
        viewModel = ProfileViewModel(api, authRepository)
        advanceUntilIdle()
        viewModel.onOpenEditUsernameDialog()
        viewModel.onUsernameInputChange("updated_name")
        var updated = 0
        viewModel.saveUsername { updated++ }
        advanceUntilIdle()
        assertEquals(0, updated)
        assertEquals("tester", viewModel.uiState.value.username)
        assertEquals("updated_name", viewModel.uiState.value.editUsernameInput)
        assertTrue(viewModel.uiState.value.showEditUsernameDialog)
        assertEquals(null, viewModel.uiState.value.editUsernameError)
        assertTrue(viewModel.uiState.value.editProfileError != null)
    }

    @Test
    fun `confirmed username write publishes the server profile once`() = testScope.runTest {
        val api = FakeProfileApi()
        api.saveAction = { api.fixture.copy(username = "server_name", currentStreak = 3) }
        viewModel = ProfileViewModel(api, authRepository)
        advanceUntilIdle()
        viewModel.onOpenEditUsernameDialog()
        viewModel.onUsernameInputChange("updated_name")
        var updated = 0
        viewModel.saveUsername { updated++ }
        viewModel.saveUsername { updated++ }
        advanceUntilIdle()
        assertEquals(1, updated)
        assertEquals("server_name", viewModel.uiState.value.username)
        assertEquals(3, viewModel.uiState.value.currentStreak)
        assertFalse(viewModel.uiState.value.showEditUsernameDialog)
    }

    private class FakeAuthRepository : AuthRepository {
        var logoutCallCount = 0
            private set
        var logoutAction: suspend () -> Unit = {}

        override suspend fun logout() {
            logoutCallCount++
            logoutAction()
        }

        override suspend fun register(username: String, email: String, password: String): ApiResult<AuthResultDto> = error("Unused")
        override suspend fun login(identifier: String, password: String): ApiResult<AuthResultDto> = error("Unused")
        override suspend fun me(): ApiResult<UserDto> = error("Unused")
        override suspend fun changePassword(currentPassword: String, newPassword: String): ChangePasswordResult = error("Unused")
        override suspend fun requestResetOtp(email: String): ApiResult<ForgotPasswordResultDto> = error("Unused")
        override suspend fun verifyResetOtp(email: String, otp: String): ApiResult<VerifyOtpResultDto> = error("Unused")
        override suspend fun resetPassword(resetToken: String, newPassword: String): ApiResult<Unit> = error("Unused")
    }

    private class FakeProfileApi : ProfileApi {
        val fixture = ProfileDto(
            id = "profile-id",
            username = "tester",
            email = "test@example.com",
            level = null,
            totalStars = 0,
            maxStars = 135,
            currentStreak = 0,
            createdAt = "2026-01-01T00:00:00Z"
        )
        var loadAction: suspend () -> ProfileDto = { fixture }
        var saveAction: suspend () -> ProfileDto = { error("Unused") }

        override suspend fun getProfile() = ApiResponse(true, "OK", loadAction())

        override suspend fun updateProfile(request: UpdateProfileRequest) =
            ApiResponse(true, "OK", saveAction())
    }
}
