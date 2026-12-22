package com.nhom21.english_learning_app.features.round

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.core.ui.components.WordChip
import com.nhom21.english_learning_app.ui.theme.English_Learning_AppTheme

@Preview(name = "Word chips · states", showBackground = true, widthDp = 320)
@Preview(name = "Word chips · large text", showBackground = true, widthDp = 320, fontScale = 1.3f)
@Composable
private fun WordChipStatesPreview() {
    English_Learning_AppTheme(dynamicColor = false) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            WordChip("apple", {})
            WordChip("selected phrase", {}, selected = true)
            WordChip("disabled", {}, enabled = false)
            WordChip("selected and locked", {}, selected = true, enabled = false)
            WordChip("correct", {}, selected = true, enabled = false, correct = true)
            WordChip("A longer phrase that wraps within the available width", {})
            FlowRow(horizontalArrangement = Arrangement.spacedBy(7.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                listOf("I", "usually", "read", "interesting", "books", "after", "dinner.").forEach {
                    WordChip(it, {})
                }
            }
        }
    }
}
