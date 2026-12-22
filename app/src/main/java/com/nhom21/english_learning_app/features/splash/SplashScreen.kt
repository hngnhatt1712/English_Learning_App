package com.nhom21.english_learning_app.features.splash

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.ui.theme.OwlaColors

@Composable
internal fun SplashScreen(
    state: SplashUiState,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier
) {
    Column(
        modifier = modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically)
    ) {
        if (state is SplashUiState.Error) {
            Image(
                painter = painterResource(R.drawable.owla_head),
                contentDescription = null,
                modifier = Modifier.size(80.dp)
                    .background(
                        if (isOwlaDarkTheme()) OwlaColors.DarkSurface else OwlaColors.LightSurface,
                        CircleShape
                    )
                    .padding(8.dp)
            )
            Text(
                text = stringResource(if (state.networkError) R.string.startup_network_error else R.string.startup_server_error),
                color = MaterialTheme.colorScheme.onBackground,
                textAlign = TextAlign.Center
            )
            Owla3DButton(
                text = stringResource(R.string.startup_retry),
                onClick = onRetry,
                modifier = Modifier.widthIn(max = 320.dp),
                textColor = OwlaColors.LightTextPrimary
            )
        } else {
            CircularProgressIndicator(modifier = Modifier.size(32.dp), color = OwlaColors.PrimaryBase)
            Text(
                text = stringResource(R.string.startup_loading),
                color = MaterialTheme.colorScheme.onBackground
            )
        }
    }
}
