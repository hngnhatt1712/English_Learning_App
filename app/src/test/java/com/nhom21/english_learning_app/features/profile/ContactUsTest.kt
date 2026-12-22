package com.nhom21.english_learning_app.features.profile

import androidx.lifecycle.SavedStateHandle
import com.nhom21.english_learning_app.BuildConfig
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.withTimeoutOrNull
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ContactUsTest {
    private val info = ContactDeviceInfo("1.0 (1)", "Google Pixel", "15 (API 35)")

    @Test
    fun emptyAndWhitespaceCannotLaunch() {
        val vm = ContactUsViewModel(SavedStateHandle())
        assertNull(vm.beginOpening(info))
        vm.updateBody(" \n\t ")
        assertNull(vm.beginOpening(info))
        vm.updateBody("Góp ý cho Owla")
        assertNotNull(vm.beginOpening(info))
    }

    @Test
    fun pastedBodyIsCappedAtOneThousandCodePointsIncludingEmoji() {
        val draft = ContactDraft().updateBody("a".repeat(999) + "🦉xyz")
        assertEquals(1_000, draft.characterCount)
        assertTrue(draft.body.endsWith("🦉"))
    }

    @Test
    fun subjectsIncludeEachCategoryNormalizeWhitespaceAndUseConfiguredRecipient() {
        ContactCategory.entries.forEach { category ->
            val mail = buildContactEmail(ContactDraft(category, " Dòng đầu\nDòng sau "), info)
            assertEquals("[Owla][${category.label}] Dòng đầu Dòng sau", mail.subject)
            assertEquals(BuildConfig.ADMIN_EMAIL, mail.recipient)
        }
    }

    @Test
    fun subjectSummaryIsShortAndHasAFallback() {
        val mail = buildContactEmail(ContactDraft(body = "a".repeat(400)), info)
        assertEquals("[Owla][Góp ý] " + "a".repeat(64), mail.subject)
        assertEquals("[Owla][Khác] Khác", buildContactEmail(ContactDraft(ContactCategory.OTHER, " "), info).subject)
    }

    @Test
    fun bodyAddsOnlyTheThreeDeviceFields() {
        val mail = buildContactEmail(ContactDraft(body = "  Nội dung\nDòng sau  "), info)
        assertEquals(
            "Nội dung\nDòng sau\n\n---\nThông tin gửi kèm\n" +
                "Phiên bản app: 1.0 (1)\nThiết bị: Google Pixel\nAndroid: 15 (API 35)",
            mail.body,
        )
    }

    @Test
    fun returnIsReportedOnceAndDraftSurvivesWithNoSecondLaunch() = runTest {
        val state = SavedStateHandle()
        val firstVm = ContactUsViewModel(state)
        firstVm.selectCategory(ContactCategory.BUG_REPORT)
        firstVm.updateBody("Dữ liệu mẫu")
        assertNotNull(firstVm.beginOpening(info))
        assertNull(firstVm.beginOpening(info))

        val restoredVm = ContactUsViewModel(state)
        assertNull(restoredVm.beginOpening(info))
        restoredVm.emailReturned()
        restoredVm.emailReturned()

        assertEquals(ContactOutcome.RETURNED_FROM_EMAIL, restoredVm.outcome.first())
        assertNull(withTimeoutOrNull(10) { restoredVm.outcome.first() })
        assertEquals(ContactDraft(ContactCategory.BUG_REPORT, "Dữ liệu mẫu"), restoredVm.draft.value)
        assertFalse(restoredVm.openingEmail.value)
    }

    @Test
    fun missingClientRequestsCopyAndLeavesTheFormUsable() = runTest {
        val vm = ContactUsViewModel(SavedStateHandle())
        vm.updateBody("Dữ liệu mẫu")
        assertNotNull(vm.beginOpening(info))
        vm.emailUnavailable()
        assertEquals(ContactOutcome.COPY_ADDRESS, vm.outcome.first())
        assertFalse(vm.openingEmail.value)
        assertNotNull(vm.beginOpening(info))
    }
}
