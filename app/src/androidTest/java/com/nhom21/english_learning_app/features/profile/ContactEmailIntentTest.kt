package com.nhom21.english_learning_app.features.profile

import android.content.Intent
import android.content.res.Configuration
import androidx.core.net.MailTo
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.nhom21.english_learning_app.BuildConfig
import com.nhom21.english_learning_app.R
import androidx.test.platform.app.InstrumentationRegistry
import java.util.Locale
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
        val target = InstrumentationRegistry.getInstrumentation().targetContext
        val config = Configuration(target.resources.configuration).apply { setLocale(Locale.forLanguageTag("vi")) }
        val localized = target.createConfigurationContext(config)
        val copy = ContactEmailCopy(
            categories = ContactCategory.entries.associateWith { localized.getString(it.labelRes) },
            attachmentTitle = localized.getString(R.string.profile_contact_attached),
            attachmentLines = listOf(
                localized.getString(R.string.profile_contact_version, info.version),
                localized.getString(R.string.profile_contact_device, info.device),
                localized.getString(R.string.profile_contact_android, info.android),
            ),
        )
        val message = "Góp ý & dấu + ? # %\ncc=qa@example.invalid"
        val email = buildContactEmail(ContactDraft(ContactCategory.BUG_REPORT, message), copy)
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
