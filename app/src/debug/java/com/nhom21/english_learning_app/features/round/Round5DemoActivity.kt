package com.nhom21.english_learning_app.features.round

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme

/** Runs the complete Round 5 interface with local debug sample responses. */
class Round5DemoActivity : ComponentActivity() {
    private val model by viewModels<Round5DemoViewModel>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            English_Learning_AppTheme(dynamicColor = false) {
                val state by model.uiState.collectAsStateWithLifecycle()
                val run by model.run.collectAsStateWithLifecycle()
                val artwork = rememberRound3DemoArtwork()
                val result = (state as? Round5UiState.Completed)?.result
                Round5Screen(
                    roundId = "${Round5DemoFixture.RoundId}-$run",
                    state = state,
                    topicName = Round5DemoFixture.TopicName,
                    previousStreak = 4,
                    milestones = Round5Milestones(
                        topicStars = result?.let { 12 + it.bestStars },
                        nextLevelName = "A2",
                    ),
                    imageContent = { key, modifier -> Round3DemoImage(artwork, key, modifier) },
                    actions = Round5Actions(
                        onExit = ::finish,
                        onRetry = model::restart,
                        onSelectOption = model::selectOption,
                        onCheckOption = model::checkOption,
                        onNextOption = model::next,
                        onRetryOption = model::retryChoice,
                        onStartRepair = model::startRepair,
                        onFinishRepair = model::finishRepair,
                        onSelectLeft = model::selectLeft,
                        onSelectRight = model::selectRight,
                        onClearPairFeedback = model::clearPairFeedback,
                        onNextMatchingQuestion = model::next,
                        claimMatchingNotice = { _, _ -> false },
                        onToken = model::selectToken,
                        onText = model::typeAnswer,
                        onMode = model::toggleKeyboard,
                        onCheckApplication = model::checkApplication,
                        onRetryAnswer = model::retryApplication,
                        onNextApplication = model::next,
                    ),
                )
            }
        }
    }
}
