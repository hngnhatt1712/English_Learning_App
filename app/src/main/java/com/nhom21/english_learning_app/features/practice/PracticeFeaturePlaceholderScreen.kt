package com.nhom21.english_learning_app.features.practice

import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.core.ui.components.Owla3DButton
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.PracticeDimens
import com.nhom21.english_learning_app.ui.theme.practiceColors

/** Navigation boundary only. No library, quiz session, or fake learning data is created here. */
@Composable
internal fun PracticeFeaturePlaceholderScreen(
    @StringRes title: Int,
    @StringRes description: Int,
    onBack: () -> Unit,
) {
    val colors = practiceColors()
    Box(Modifier.fillMaxSize().background(colors.background), contentAlignment = Alignment.TopCenter) {
        Column(Modifier.widthIn(max = PracticeDimens.maxWidth).fillMaxWidth()
            .verticalScroll(rememberScrollState()).padding(PracticeDimens.sectionGap),
            verticalArrangement = Arrangement.spacedBy(24.dp)) {
            Text(stringResource(title), style = OwlaType.h1, color = colors.ink)
            Text(stringResource(R.string.practice_coming_soon),
                style = OwlaType.h2.copy(fontSize = 20.sp), color = colors.ink)
            Text(stringResource(description), style = OwlaType.body.copy(fontWeight = FontWeight.Medium), color = colors.muted)
            Owla3DButton(stringResource(R.string.practice_back), onBack, height = 56.dp,
                labelStyle = OwlaType.button.copy(fontSize = 18.sp), textColor = OwlaColors.LightTextPrimary)
        }
    }
}
