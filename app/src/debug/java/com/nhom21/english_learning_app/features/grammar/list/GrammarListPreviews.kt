package com.nhom21.english_learning_app.features.grammar.list

import android.content.res.Configuration
import androidx.compose.runtime.Composable
import androidx.compose.ui.tooling.preview.Preview
import com.nhom21.english_learning_app.domain.model.ContentStatus
import com.nhom21.english_learning_app.domain.model.GrammarLessonSummary
import com.nhom21.english_learning_app.domain.model.Level

@Preview(name = "Grammar · compact · 130%", widthDp = 320, heightDp = 640, fontScale = 1.3f, locale = "vi")
@Composable
private fun GrammarLessonListPreview() {
    GrammarListScreen(grammarPreviewState(GrammarListMode.LESSON), {}, {}, {}, {})
}

@Preview(name = "Grammar Quiz · dark", widthDp = 375, heightDp = 760, locale = "vi",
    uiMode = Configuration.UI_MODE_NIGHT_YES)
@Composable
private fun GrammarQuizListPreview() {
    GrammarListScreen(grammarPreviewState(GrammarListMode.QUIZ), {}, {}, {}, {})
}

private fun grammarPreviewState(mode: GrammarListMode) = GrammarListUiState(
    mode = mode,
    levels = listOf(
        Level("a1", "A1", null, 1, ContentStatus.UNLOCKED),
        Level("a2", "A2", null, 2, ContentStatus.UNLOCKED),
        Level("b1", "B1", null, 3, ContentStatus.LOCKED),
    ),
    content = GrammarListContent.Ready(
        listOf(
            GrammarLessonSummary("present-simple", "a1", "Present Simple", 1, 80.0),
            GrammarLessonSummary("articles", "a1", "Articles", 2, null),
            GrammarLessonSummary("present-continuous", "a2", "Present Continuous", 1, 0.0),
        ),
    ),
)
