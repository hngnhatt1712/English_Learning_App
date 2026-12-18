package com.nhom21.english_learning_app

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.nhom21.english_learning_app.core.navigation.AppNavHost
import com.nhom21.english_learning_app.core.network.SessionEvents
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.core.notifications.NotificationSession
import com.nhom21.english_learning_app.features.splash.SplashScreen
import com.nhom21.english_learning_app.features.splash.SplashUiState
import com.nhom21.english_learning_app.features.splash.SplashViewModel
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * Main entry-point Activity for Owla English.
 * Hosts [AppNavHost] inside the application theme and wires [SessionEvents] for 401 session expiration.
 */
@AndroidEntryPoint
class MainActivity : ComponentActivity() {

    @Inject lateinit var sessionEvents: SessionEvents
    @Inject lateinit var notifications: NotificationSession
    @Inject lateinit var tokens: TokenManager

    private val splash: SplashViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (splash.acceptInitialIntent() &&
            intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0
        ) receiveLink(intent)
        enableEdgeToEdge()
        setContent {
            val startup by splash.state.collectAsStateWithLifecycle()
            English_Learning_AppTheme {
                Scaffold(modifier = Modifier.fillMaxSize()) { innerPadding ->
                    val contentModifier = Modifier.padding(innerPadding).consumeWindowInsets(innerPadding)
                    when (val state = startup) {
                        is SplashUiState.Ready -> key(splash.navigationKey) {
                            AppNavHost(
                                startDestination = state.destination,
                                modifier = contentModifier,
                                sessionEvents = sessionEvents,
                                notificationLinks = notifications.links,
                                tokens = tokens
                            )
                        }
                        else -> SplashScreen(state, splash::restore, contentModifier)
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receiveLink(intent)
    }

    private fun receiveLink(intent: Intent?) {
        val link = NotificationSession.resolve(intent) ?: return
        notifications.links.offer(link)
        // The launch intent represents an event. Do not keep it as the Activity's current intent.
        setIntent(Intent(Intent.ACTION_MAIN))
    }
}
