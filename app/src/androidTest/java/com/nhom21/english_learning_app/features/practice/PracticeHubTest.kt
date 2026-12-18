package com.nhom21.english_learning_app.features.practice

import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.rememberNavController
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.navigation.FlashcardLibrary
import com.nhom21.english_learning_app.core.navigation.MainGraph
import com.nhom21.english_learning_app.core.navigation.MainScaffold
import com.nhom21.english_learning_app.core.navigation.MainTab
import com.nhom21.english_learning_app.core.navigation.Practice
import com.nhom21.english_learning_app.core.navigation.VocabularyQuizSetup
import com.nhom21.english_learning_app.core.navigation.mainGraph
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.ui.components.OwlaBottomBar
import androidx.compose.foundation.layout.Column
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

/** Device tests are supplied separately from the JVM suite; they require an explicit connected run. */
class PracticeHubTest {
    @get:Rule val compose = createComposeRule()

    @Test fun unknownZeroOneAndManyDueWordsKeepBothBadgesInSync() {
        var state by mutableStateOf(PracticeHubUiState())
        compose.setContent {
            Column {
                PracticeHubScreen(state, {}, {}, {}, Modifier.weight(1f))
                OwlaBottomBar(MainTab.PRACTICE, {}, hasPracticeNotification = state.hasDueWords)
            }
        }
        val badge = SemanticsMatcher.expectValue(SemanticsProperties.StateDescription, "Words due for review")
        compose.onAllNodes(badge).assertCountEquals(0)
        compose.onAllNodesWithText("You're all caught up!").assertCountEquals(0)
        compose.runOnIdle { state = PracticeHubUiState(0, false) }
        compose.onNodeWithText("You're all caught up!").assertExists()
        compose.onAllNodes(badge).assertCountEquals(0)
        compose.runOnIdle { state = PracticeHubUiState(1, false) }
        compose.onNodeWithText("1 word due").assertExists()
        compose.onNode(badge and hasText("Practice")).assertIsSelected()
        compose.runOnIdle { state = PracticeHubUiState(8, false) }
        compose.onNodeWithText("8 words due").assertExists()
        compose.runOnIdle { state = PracticeHubUiState() }
        compose.onAllNodes(badge).assertCountEquals(0)
        compose.onAllNodesWithText("8 words due").assertCountEquals(0)
    }

    @Test fun localFailureKeepsNavigationAvailableAndRetryUsableWithGrammarDisabled() {
        var opened = 0
        var retries = 0
        compose.setContent {
            PracticeHubScreen(PracticeHubUiState(null, false, ApiErrorType.NETWORK),
                { opened++ }, { opened++ }, { retries++ })
        }
        compose.onNodeWithText("Flashcards").performClick()
        compose.onNodeWithText("Vocabulary Quiz").performClick()
        assertEquals(2, opened)
        compose.onNodeWithText("Grammar").performScrollTo().assertIsNotEnabled()
        compose.onNodeWithText("Grammar Quiz").performScrollTo().assertIsNotEnabled()
        compose.onNodeWithText("Try again").performScrollTo().performClick()
        assertEquals(1, retries)
    }

    @Test fun bothPlaceholderDestinationsReturnToTheSamePracticeTab() {
        compose.setContent {
            val nav = rememberNavController()
            MainScaffold(nav) { padding ->
                NavHost(nav, startDestination = MainGraph, modifier = Modifier.padding(padding)) {
                    mainGraph(
                        startDestination = Practice,
                        flashcardLibrary = {
                            PracticeFeaturePlaceholderScreen(R.string.practice_flashcards,
                                R.string.practice_flashcards_placeholder, { nav.popBackStack() })
                        },
                        vocabularyQuizSetup = {
                            PracticeFeaturePlaceholderScreen(R.string.practice_vocabulary_quiz,
                                R.string.practice_quiz_placeholder, { nav.popBackStack() })
                        },
                    ) { tab, _ ->
                        if (tab == MainTab.PRACTICE) {
                            PracticeHubScreen(PracticeHubUiState(0, false),
                                { nav.navigate(FlashcardLibrary) { launchSingleTop = true } },
                                { nav.navigate(VocabularyQuizSetup) { launchSingleTop = true } }, {})
                        } else Text(tab.name)
                    }
                }
            }
        }
        for (tile in listOf("Flashcards", "Vocabulary Quiz")) {
            compose.onNodeWithText(tile).performClick()
            compose.onAllNodesWithTag("OwlaBottomBar").assertCountEquals(0)
            compose.onNodeWithText("Coming soon").assertExists()
            compose.onNodeWithText("Back to Practice").performClick()
            compose.onNode(hasText("Practice") and isSelectable()).assertIsSelected()
            compose.onNodeWithText("Grammar").assertExists()
        }
    }
}
