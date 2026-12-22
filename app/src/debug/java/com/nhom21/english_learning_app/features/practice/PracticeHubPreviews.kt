package com.nhom21.english_learning_app.features.practice

import android.content.res.Configuration
import androidx.compose.runtime.Composable
import androidx.compose.ui.tooling.preview.Preview
import com.nhom21.english_learning_app.core.network.ApiErrorType

@Preview(name = "Light · 8 due", showBackground = true, widthDp = 375, heightDp = 812)
@Preview(name = "Dark · 8 due", showBackground = true, widthDp = 375, heightDp = 812,
    uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun PracticeHubDuePreview() {
    PracticeHubScreen(PracticeHubUiState(8, false), {}, {}, {}, {}, {})
}

@Preview(name = "Small · 1 due · large text", showBackground = true, widthDp = 320, heightDp = 640, fontScale = 1.3f)
@Composable
private fun PracticeHubSinglePreview() {
    PracticeHubScreen(PracticeHubUiState(1, false), {}, {}, {}, {}, {})
}

@Preview(name = "Caught up", showBackground = true, widthDp = 375, heightDp = 812)
@Composable
private fun PracticeHubEmptyPreview() {
    PracticeHubScreen(PracticeHubUiState(0, false), {}, {}, {}, {}, {})
}

@Preview(name = "Loading · no invented count", showBackground = true, widthDp = 375, heightDp = 812)
@Composable
private fun PracticeHubLoadingPreview() {
    PracticeHubScreen(PracticeHubUiState(), {}, {}, {}, {}, {})
}

@Preview(name = "Offline · cached count", showBackground = true, widthDp = 375, heightDp = 812)
@Composable
private fun PracticeHubOfflinePreview() {
    PracticeHubScreen(PracticeHubUiState(8, false, ApiErrorType.NETWORK), {}, {}, {}, {}, {})
}

@Preview(name = "Landscape", showBackground = true, widthDp = 812, heightDp = 375)
@Preview(name = "Tablet", showBackground = true, widthDp = 800, heightDp = 1000)
@Composable
private fun PracticeHubWidePreview() {
    PracticeHubScreen(PracticeHubUiState(8, false), {}, {}, {}, {}, {})
}
