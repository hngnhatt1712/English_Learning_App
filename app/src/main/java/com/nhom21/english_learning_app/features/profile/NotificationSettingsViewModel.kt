package com.nhom21.english_learning_app.features.profile

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.SessionRequest
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.remote.api.NotificationsApi
import com.nhom21.english_learning_app.data.remote.dto.NotificationSettingsDto
import dagger.hilt.android.lifecycle.HiltViewModel
import java.io.IOException
import java.util.Locale
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.serialization.SerializationException
import retrofit2.HttpException

internal sealed interface NotificationSettingsState {
    data object Loading : NotificationSettingsState
    data class Error(val message: String) : NotificationSettingsState
    data class Ready(
        val settings: NotificationSettingsDto,
        val saving: Boolean = false,
        val saved: Boolean = false,
        val saveError: String? = null,
    ) : NotificationSettingsState
}

internal val NotificationSettingsDto.canSetReminderTime: Boolean
    get() = dailyReminderEnabled || reviewReminderEnabled

internal fun formatReminderTime(hour: Int, minute: Int): String =
    String.format(Locale.ROOT, "%02d:%02d", hour, minute)

private fun isReminderTime(value: String): Boolean =
    value.length == 5 && value[2] == ':' &&
        listOf(0, 1, 3, 4).all { value[it] in '0'..'9' } &&
        value.substring(0, 2).toInt() in 0..23 && value.substring(3).toInt() in 0..59

@HiltViewModel
internal class NotificationSettingsViewModel @Inject constructor(
    private val api: NotificationsApi,
    private val tokens: TokenManager,
    private val errors: ApiErrorParser,
) : ViewModel() {
    private val mutableState = MutableStateFlow<NotificationSettingsState>(NotificationSettingsState.Loading)
    val state = mutableState.asStateFlow()

    private var owner: SessionSnapshot? = null
    private var confirmed: NotificationSettingsDto? = null
    private var loadJob: Job? = null
    private var saveJob: Job? = null

    init {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChanged { old, new ->
                old?.generation == new?.generation && old?.accessToken == new?.accessToken
            }.collect { session ->
                loadJob?.cancel()
                saveJob?.cancel()
                owner = session
                confirmed = null
                mutableState.value = NotificationSettingsState.Loading
                if (session != null) load(session)
            }
        }
    }

    fun retry() {
        val session = owner ?: return
        if (mutableState.value is NotificationSettingsState.Error) load(session)
    }

    fun setDaily(enabled: Boolean) = change { it.copy(dailyReminderEnabled = enabled) }

    fun setReview(enabled: Boolean) = change { it.copy(reviewReminderEnabled = enabled) }

    fun setTime(hour: Int, minute: Int) {
        if (hour !in 0..23 || minute !in 0..59) return
        change { if (it.canSetReminderTime) it.copy(reminderTime = formatReminderTime(hour, minute)) else it }
    }

    private fun load(session: SessionSnapshot) {
        mutableState.value = NotificationSettingsState.Loading
        loadJob = viewModelScope.launch {
            val result = request { api.getSettings(SessionRequest(session)) }
            if (!tokens.isCurrent(session)) return@launch
            confirmed = result.settings
            mutableState.value = result.settings?.let { NotificationSettingsState.Ready(it) }
                ?: NotificationSettingsState.Error(errorText(result.error, saving = false))
        }
    }

    private fun change(transform: (NotificationSettingsDto) -> NotificationSettingsDto) {
        val session = owner ?: return
        val ready = mutableState.value as? NotificationSettingsState.Ready ?: return
        val next = transform(ready.settings)
        if (next == ready.settings) return
        mutableState.value = NotificationSettingsState.Ready(next, saving = true)
        if (saveJob?.isActive == true) return

        saveJob = viewModelScope.launch {
            delay(180)
            while (tokens.isCurrent(session)) {
                val saved = confirmed ?: return@launch
                val pending = (mutableState.value as? NotificationSettingsState.Ready)?.settings ?: return@launch
                if (pending == saved) {
                    mutableState.value = NotificationSettingsState.Ready(saved, saved = true)
                    return@launch
                }

                val result = request { api.updateSettings(pending, SessionRequest(session)) }
                if (!tokens.isCurrent(session)) return@launch
                val server = result.settings
                if (server == null) {
                    mutableState.value = NotificationSettingsState.Ready(
                        saved, saveError = errorText(result.error, saving = true),
                    )
                    return@launch
                }

                confirmed = server
                val latest = (mutableState.value as? NotificationSettingsState.Ready)?.settings
                if (latest == pending || latest == server) {
                    mutableState.value = NotificationSettingsState.Ready(server, saved = true)
                    return@launch
                }
            }
        }
    }

    fun dismissSaveError(message: String) {
        val ready = mutableState.value as? NotificationSettingsState.Ready ?: return
        if (ready.saveError == message) mutableState.value = ready.copy(saveError = null)
    }

    private data class Result(
        val settings: NotificationSettingsDto? = null,
        val error: ApiErrorType = ApiErrorType.UNKNOWN,
    )

    private suspend fun request(call: suspend () -> ApiResponse<NotificationSettingsDto>): Result = try {
        val response = call()
        val settings = response.data?.takeIf { isReminderTime(it.reminderTime) }
        if (response.status && settings != null) Result(settings)
        else Result(error = ApiErrorType.fromWire(response.error?.type))
    } catch (e: HttpException) {
        Result(error = errors.parse(e.response()?.errorBody()?.string(), e.code()).type)
    } catch (_: IOException) {
        Result(error = ApiErrorType.NETWORK)
    } catch (_: SerializationException) {
        Result()
    }

    private fun errorText(error: ApiErrorType, saving: Boolean): String = when {
        error == ApiErrorType.NETWORK -> "Không có kết nối. Kiểm tra mạng rồi thử lại."
        saving -> "Chưa lưu được cài đặt. Bạn có thể thử lại."
        else -> "Chưa tải được cài đặt thông báo."
    }
}
