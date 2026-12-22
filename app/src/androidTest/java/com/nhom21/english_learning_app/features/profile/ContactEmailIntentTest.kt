package com.nhom21.english_learning_app.features.profile

import android.content.Intent
import androidx.core.net.MailTo
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.nhom21.english_learning_app.BuildConfig
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith

/** Checks the real Android URI/Intent implementation without sending or opening email. */
@RunWith(AndroidJUnit4::class)
class ContactEmailIntentTest {
    @Test
    fun sendToPreservesVietnameseAndReservedCharactersWithoutAddingRecipients() {
        val info = ContactDeviceInfo("1.0 (1)", "Google Pixel", "15 (API 35)")
        val message = "Góp ý & dấu + ? # %\ncc=qa@example.invalid"
        val email = buildContactEmail(ContactDraft(ContactCategory.BUG_REPORT, message), info)
        val intent = email.toIntent()
        val decoded = MailTo.parse(requireNotNull(intent.data).toString())

        assertEquals(Intent.ACTION_SENDTO, intent.action)
        assertEquals("mailto", intent.data?.scheme)
        assertNull(intent.type)
        assertEquals(BuildConfig.ADMIN_EMAIL, decoded.to)
        assertEquals(email.subject, decoded.subject)
        assertEquals(email.body, decoded.body)
        assertNull(decoded.cc)
        assertNull(decoded.bcc)
        assertEquals(listOf(BuildConfig.ADMIN_EMAIL), intent.getStringArrayExtra(Intent.EXTRA_EMAIL)?.toList())
        assertEquals(email.subject, intent.getStringExtra(Intent.EXTRA_SUBJECT))
        assertEquals(email.body, intent.getStringExtra(Intent.EXTRA_TEXT))
    }
}
