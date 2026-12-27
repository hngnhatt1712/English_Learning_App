package com.nhom21.english_learning_app.features.auth

import com.nhom21.english_learning_app.R
import androidx.test.platform.app.InstrumentationRegistry
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertIsNotFocused
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performScrollTo
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class AuthKeyboardTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun loginNextFocusesPasswordAndInvalidDoneDoesNotSubmit() {
        var submits = 0
        compose.setContent {
            English_Learning_AppTheme { LoginScreen(onLoginClick = { submits++ }) }
        }

        input(0).performScrollTo().performClick().assertIsFocused().performImeAction()
        input(1).assertIsFocused().performImeAction()
        input(1).assertIsNotFocused()
        compose.runOnIdle { assertEquals(0, submits) }
        compose.onNodeWithText(resource(R.string.auth_login)).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun validLoginDoneSubmitsOnce() {
        var submits = 0
        compose.setContent {
            English_Learning_AppTheme {
                LoginScreen(
                    uiState = LoginUiState(identifier = "fixture", password = "Fixture9"),
                    onLoginClick = { submits++ },
                )
            }
        }

        input(1).performScrollTo().performClick().performImeAction()
        compose.runOnIdle { assertEquals(1, submits) }
    }

    @Test
    fun registrationNextTraversesFieldsAndDoneDismisses() {
        var submits = 0
        compose.setContent {
            English_Learning_AppTheme { SignUpScreen(onRegisterClick = { submits++ }) }
        }

        input(0).performScrollTo().performClick()
        for (index in 0..2) {
            input(index).assertIsFocused().performImeAction()
        }
        input(3).assertIsFocused().performImeAction()
        input(3).assertIsNotFocused()
        compose.runOnIdle { assertEquals(0, submits) }
        compose.onNodeWithText(resource(R.string.auth_signup_cta)).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun recoveryRequestNextFocusesCaptchaAndDoneLeavesSubmitToButton() {
        recovery(ForgotPasswordStep.REQUEST_CODE, fieldCount = 2, submitLabel = resource(R.string.auth_reset_send_code))
    }

    @Test
    fun recoveryVerifyDoneDoesNotSubmitAnIncompleteCode() {
        recovery(ForgotPasswordStep.VERIFY_OTP, fieldCount = 1, submitLabel = resource(R.string.auth_reset_confirm_otp))
    }

    @Test
    fun recoveryResetNextFocusesConfirmationAndInvalidDoneDoesNotSubmit() {
        recovery(ForgotPasswordStep.RESET_PASSWORD, fieldCount = 2, submitLabel = resource(R.string.auth_reset_change_password))
    }

    private fun recovery(step: ForgotPasswordStep, fieldCount: Int, submitLabel: String) {
        var submits = 0
        compose.setContent {
            English_Learning_AppTheme {
                ForgotPasswordScreen(
                    uiState = ForgotPasswordUiState(currentStep = step),
                    onSendCodeClick = { submits++ },
                    onVerifyOtpClick = { submits++ },
                    onResetPasswordClick = { submits++ },
                )
            }
        }

        input(0).performScrollTo().performClick().assertIsFocused()
        if (fieldCount == 2) input(0).performImeAction()
        input(fieldCount - 1).assertIsFocused().performImeAction()
        input(fieldCount - 1).assertIsNotFocused()
        compose.runOnIdle { assertEquals(0, submits) }
        compose.onNodeWithText(submitLabel, substring = true).performScrollTo().assertIsDisplayed()
    }

    private fun resource(id: Int) = InstrumentationRegistry.getInstrumentation().targetContext.getString(id)

    private fun input(index: Int) = compose.onAllNodes(hasSetTextAction())[index]
}
