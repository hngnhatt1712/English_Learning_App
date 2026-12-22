package com.nhom21.english_learning_app.features.profile

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.receiveAsFlow

internal enum class ContactOutcome { RETURNED_FROM_EMAIL, COPY_ADDRESS }

@HiltViewModel
internal class ContactUsViewModel @Inject constructor(private val savedState: SavedStateHandle) : ViewModel() {
    private val draftState = MutableStateFlow(
        ContactDraft(savedState["category"] ?: ContactCategory.FEEDBACK)
            .updateBody(savedState["body"] ?: "")
    )
    val draft = draftState.asStateFlow()
    val openingEmail = savedState.getStateFlow("openingEmail", false)
    private val outcomes = Channel<ContactOutcome>(Channel.UNLIMITED)
    val outcome = outcomes.receiveAsFlow()

    fun selectCategory(category: ContactCategory) {
        savedState["category"] = category
        draftState.value = draftState.value.copy(category = category)
    }

    fun updateBody(body: String) {
        val updated = draftState.value.updateBody(body)
        savedState["body"] = updated.body
        draftState.value = updated
    }

    fun beginOpening(info: ContactDeviceInfo): ContactEmail? {
        val current = draftState.value
        if (!current.canOpenEmail || openingEmail.value) return null
        savedState["openingEmail"] = true
        return buildContactEmail(current, info)
    }

    fun emailReturned() = finish(ContactOutcome.RETURNED_FROM_EMAIL)

    fun emailUnavailable() = finish(ContactOutcome.COPY_ADDRESS)

    private fun finish(outcome: ContactOutcome) {
        if (!openingEmail.value) return
        savedState["openingEmail"] = false
        outcomes.trySend(outcome)
    }
}
