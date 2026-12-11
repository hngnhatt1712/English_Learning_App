package com.nhom21.english_learning_app.features.flashcard

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

internal abstract class FlashcardSessionViewModel(private val tokens: TokenManager) : ViewModel() {
    protected var session: SessionSnapshot? = null
        private set
    protected var generation = 0L
        private set

    protected fun observeSession(reset: () -> Unit, load: () -> Unit) {
        viewModelScope.launch {
            tokens.registration.map { it.session }.distinctUntilChangedBy { it?.generation }.collect {
                session = it
                generation++
                reset()
                if (it != null) load()
            }
        }
    }

    protected suspend fun current(expected: SessionSnapshot, epoch: Long): Boolean =
        tokens.isCurrent(expected) && generation == epoch
}
