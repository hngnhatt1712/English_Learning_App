package com.nhom21.english_learning_app.features.profile

import com.nhom21.english_learning_app.BuildConfig

internal data class ContactDraft(
    val category: ContactCategory = ContactCategory.FEEDBACK,
    val body: String = "",
) {
    val characterCount: Int get() = body.codePointCount(0, body.length)
    val canOpenEmail: Boolean get() = body.isNotBlank()

    fun updateBody(value: String) = copy(body = value.limitCodePoints(MaxCharacters))

    companion object {
        const val MaxCharacters = 1_000
    }
}

internal data class ContactDeviceInfo(
    val version: String,
    val device: String,
    val android: String,
) {
    fun lines() = listOf(
        "Phiên bản app: $version",
        "Thiết bị: $device",
        "Android: $android",
    )
}

internal data class ContactEmail(val recipient: String, val subject: String, val body: String)

private val subjectWhitespace = Regex("[\\s\\p{Z}]+")

internal fun buildContactEmail(draft: ContactDraft, info: ContactDeviceInfo): ContactEmail {
    val message = draft.body.trim()
    val category = draft.category.label
    val summary = message.replace(subjectWhitespace, " ").limitCodePoints(64).trimEnd().ifBlank { category }
    return ContactEmail(
        recipient = BuildConfig.ADMIN_EMAIL,
        subject = "[Owla][$category] $summary",
        body = "$message\n\n---\nThông tin gửi kèm\n" + info.lines().joinToString("\n"),
    )
}

private fun String.limitCodePoints(limit: Int): String =
    if (codePointCount(0, length) <= limit) this else substring(0, offsetByCodePoints(0, limit))
