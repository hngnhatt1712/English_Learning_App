package com.nhom21.english_learning_app.features.splash

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.navigation.AppNavTransitions
import com.nhom21.english_learning_app.core.navigation.Login
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.repository.AuthRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import java.io.IOException
import java.util.UUID
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

internal sealed interface SplashUiState {
    data object Loading : SplashUiState
    data class Error(val networkError: Boolean) : SplashUiState
    data class Ready(val destination: Any) : SplashUiState
}

@HiltViewModel
internal class SplashViewModel @Inject constructor(
    private val tokens: TokenManager,
    private val auth: AuthRepository
) : ViewModel() {
    // Keep navigation across rotation, but revalidate and start a new graph after process death.
    val navigationKey: String = UUID.randomUUID().toString()
    private val mutableState = MutableStateFlow<SplashUiState>(SplashUiState.Loading)
    val state = mutableState.asStateFlow()
    private var restoreJob: Job? = null
    private var receivedInitialIntent = false

    init {
        restore()
    }

    /** Configuration changes keep this ViewModel even when Android recreates the Activity. */
    fun acceptInitialIntent(): Boolean {
        if (receivedInitialIntent) return false
        receivedInitialIntent = true
        return true
    }

    fun restore() {
        if (restoreJob?.isActive == true) return
        mutableState.value = SplashUiState.Loading
        restoreJob = viewModelScope.launch {
            mutableState.value = try {
                restoreSession()
            } catch (_: IOException) {
                SplashUiState.Error(networkError = true)
            }
        }
    }

    private suspend fun restoreSession(): SplashUiState {
        while (true) {
            val session = tokens.snapshot().session ?: return SplashUiState.Ready(Login)
            val result = auth.me()
            if (result is ApiResult.Failure && result.error.httpStatus == 401 &&
                result.error.type == ApiErrorType.UNAUTHORIZED
            ) {
                tokens.clearIfCurrent(session)
                // The interceptor normally cleared this generation already. Re-read in case a
                // newer session was established while /auth/me was in flight.
                continue
            }
            if (!tokens.isCurrent(session)) continue
            return when (result) {
                is ApiResult.Success ->
                    SplashUiState.Ready(AppNavTransitions.onLoginSuccess(result.data.selectedLevelId).destination)
                is ApiResult.Failure -> SplashUiState.Error(result.error.type == ApiErrorType.NETWORK)
            }
        }
    }
}
