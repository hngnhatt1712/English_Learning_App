package com.nhom21.english_learning_app.features.review

import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.isOwlaDarkTheme
import com.nhom21.english_learning_app.ui.theme.roundColors

internal enum class ResultStatTone(private val base: Color, private val shadow: Color) {
    Accuracy(OwlaColors.PrimaryBase, OwlaColors.PrimaryShadow),
    Streak(OwlaColors.AccentBase, OwlaColors.AccentShadow),
    Stars(OwlaColors.SecondaryBase, OwlaColors.SecondaryShadow),
    CorrectAnswers(OwlaColors.SuccessBase, OwlaColors.SuccessShadow);

    val band: Color get() = base

    /** The bright base color is unreadable on white, above all the yellow, so light mode darkens it. */
    fun number(dark: Boolean): Color =
        if (dark) base else lerp(shadow, OwlaColors.LightTextPrimary, if (this == Stars) 0.5f else 0.35f)
}

/** Dark text passes AA on all four bands, in light and in dark mode. */
internal val ResultBandInk = OwlaColors.LightTextPrimary

internal val ResultStatLabelStyle = OwlaType.button.copy(fontSize = 13.sp, lineHeight = 18.sp)
internal val ResultStatNumberStyle = OwlaType.display.copy(fontSize = 28.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold)

/**
 * One value of a result page. Flat on purpose: a 3D base would make it look like a button.
 * [value] may still be counting up; [spoken] is the whole sentence for screen readers, with the final value.
 */
@Composable
internal fun ResultStatCard(
    tone: ResultStatTone,
    label: String,
    value: () -> String,
    spoken: String,
    labelStyle: TextStyle,
    numberStyle: TextStyle,
    modifier: Modifier = Modifier,
) {
    val shape = RoundedCornerShape(20.dp)
    Column(
        modifier.clip(shape).background(roundColors().surface).border(2.dp, tone.band, shape)
            .clearAndSetSemantics { contentDescription = spoken },
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(Modifier.fillMaxWidth().background(tone.band).padding(vertical = 6.dp), Alignment.Center) {
            Text(label, style = labelStyle, color = ResultBandInk, maxLines = 1, softWrap = false)
        }
        Column(
            Modifier.padding(top = 12.dp, bottom = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            StatIcon(tone)
            StatNumber(value, numberStyle, tone.number(isOwlaDarkTheme()))
        }
    }
}

/** Reads the running value on its own, so counting up recomposes one text only. */
@Composable
private fun StatNumber(value: () -> String, style: TextStyle, color: Color) {
    Text(value(), style = style, color = color, textAlign = TextAlign.Center, maxLines = 1, softWrap = false)
}

@Composable
private fun StatIcon(tone: ResultStatTone) {
    val modifier = Modifier.size(32.dp)
    when (tone) {
        ResultStatTone.Accuracy -> StatImage(R.drawable.target, modifier)
        ResultStatTone.Streak -> StatImage(R.drawable.ic_streak, modifier)
        ResultStatTone.Stars -> Icon(painterResource(R.drawable.ic_star), null, modifier, tint = tone.band)
        ResultStatTone.CorrectAnswers -> Icon(Icons.Rounded.CheckCircle, null, modifier, tint = tone.band)
    }
}

@Composable
private fun StatImage(@DrawableRes id: Int, modifier: Modifier) = Image(painterResource(id), null, modifier)
