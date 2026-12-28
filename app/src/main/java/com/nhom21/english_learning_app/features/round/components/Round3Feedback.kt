package com.nhom21.english_learning_app.features.round.components

import androidx.compose.ui.res.pluralStringResource
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas as BitmapCanvas
import android.graphics.Paint
import android.graphics.RectF
import android.util.Base64
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asAndroidPath
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import com.nhom21.english_learning_app.R
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import kotlin.math.ceil

@Composable
internal fun MatchingLoading(onExit: () -> Unit) {
    val colors = matchingColors
    BoxWithConstraints(Modifier.fillMaxSize().background(colors.background).safeDrawingPadding()) {
        val contentHeight = maxHeight
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).heightIn(min = contentHeight)
                .padding(horizontal = 22.dp, vertical = 14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Row(Modifier.fillMaxWidth()) { MatchingBackButton(onExit, close = true) }
            Spacer(Modifier.height((contentHeight * 0.20f).coerceIn(38.dp, 120.dp)))
            MatchingMascot(204, framed = true)
            Spacer(Modifier.height(15.dp))
            Text(stringResource(R.string.round_loading), style = matchingTextStyle(28, 850), color = colors.accent)
            Spacer(Modifier.height(26.dp))
            LinearProgressIndicator(
                modifier = Modifier.widthIn(max = 260.dp).fillMaxWidth().height(9.dp).clip(CircleShape),
                color = colors.accent, trackColor = colors.track,
            )
            Spacer(Modifier.height(15.dp))
            Text(
                stringResource(R.string.round3_loading_body), style = matchingTextStyle(14, 620),
                color = colors.muted, textAlign = TextAlign.Center,
            )
        }
    }
}

@Composable
internal fun MatchingStatusScreen(
    title: Int,
    description: Int,
    action: Int?,
    onAction: () -> Unit,
    onExit: () -> Unit,
) {
    Box(Modifier.fillMaxSize().background(matchingColors.background).safeDrawingPadding()) {
        Box(Modifier.padding(horizontal = 22.dp, vertical = 14.dp)) { MatchingBackButton(onExit) }
        Box(
            Modifier.align(Alignment.Center).padding(horizontal = 22.dp).widthIn(max = 382.dp)
                .verticalScroll(rememberScrollState()),
        ) {
            MatchingStatusCard(title, description, action, onAction)
        }
    }
}

@Composable
internal fun MatchingStatusCard(title: Int, description: Int, action: Int?, onAction: () -> Unit) {
    val colors = matchingColors
    val loading = action == null
    Column(
        Modifier.fillMaxWidth().background(colors.background, RoundedCornerShape(17.dp))
            .border(1.dp, colors.border, RoundedCornerShape(17.dp))
            .padding(horizontal = 16.dp, vertical = 13.dp)
            .semantics { liveRegion = LiveRegionMode.Polite },
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Row(horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier.size(30.dp).background(if (loading) colors.selectedFace else colors.wrongFace, CircleShape),
                contentAlignment = Alignment.Center,
            ) {
                if (loading) {
                    CircularProgressIndicator(Modifier.size(15.dp), color = colors.selectedInk, strokeWidth = 2.dp)
                } else {
                    Text("!", style = matchingTextStyle(16, 800), color = colors.wrongInk)
                }
            }
            Text(stringResource(title), style = matchingTextStyle(16, 740), color = colors.ink)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                stringResource(description), Modifier.weight(1f), style = matchingTextStyle(13, 570),
                color = colors.muted,
            )
            if (action != null) {
                MatchingButton(
                    stringResource(action), onAction, Modifier.width(95.dp), tone = MatchingButtonTone.Yellow, compact = true,
                )
            }
        }
    }
}

@Composable
internal fun MatchingExitDialog(repairing: Boolean, onStay: () -> Unit, onLeave: () -> Unit) {
    Dialog(onDismissRequest = onStay) { MatchingExitPanel(repairing, onStay, onLeave) }
}

@Composable
internal fun MatchingExitPanel(repairing: Boolean, onStay: () -> Unit, onLeave: () -> Unit) {
    val colors = matchingColors
    Column(
        Modifier.widthIn(max = 324.dp).fillMaxWidth().background(colors.border, RoundedCornerShape(25.dp))
            .padding(bottom = 6.dp)
            .background(colors.surface, RoundedCornerShape(25.dp)).verticalScroll(rememberScrollState())
            .padding(horizontal = 23.dp, vertical = 26.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        MatchingMascot(96, framed = true)
        Spacer(Modifier.height(17.dp))
        Text(
            stringResource(if (repairing) R.string.round3_leave_repair else R.string.round_leave_title),
            style = matchingTextStyle(25, 800), color = colors.accent, textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(12.dp))
        Text(
            stringResource(if (repairing) R.string.round3_leave_repair_body else R.string.round3_exit_body),
            style = matchingTextStyle(14, 550), color = colors.muted, textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(29.dp))
        MatchingButton(stringResource(R.string.round_keep_learning), onStay)
        Spacer(Modifier.height(15.dp))
        MatchingButton(
            stringResource(if (repairing) R.string.round3_view_result else R.string.round_leave),
            onLeave, tone = MatchingButtonTone.Neutral,
        )
    }
}

@Composable
internal fun MatchingRepairIntro(total: Int, onStart: () -> Unit, onExit: () -> Unit, onSkip: (() -> Unit)? = null) {
    val colors = matchingColors
    Box(Modifier.fillMaxSize().background(colors.background).safeDrawingPadding()) {
        Column(
            Modifier.align(Alignment.Center).widthIn(max = 382.dp).fillMaxWidth()
                .verticalScroll(rememberScrollState()).padding(22.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            MatchingMascot(160)
            Text(
                pluralStringResource(R.plurals.round3_repair_intro, total, total),
                style = matchingTextStyle(26, 800), textAlign = TextAlign.Center, color = colors.accent,
            )
            Text(
                stringResource(R.string.round3_repair_hint),
                style = matchingTextStyle(14), textAlign = TextAlign.Center, color = colors.muted,
            )
            MatchingButton(stringResource(R.string.round3_start_repair), onStart)
            onSkip?.let {
                TextButton(onClick = it, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text(stringResource(R.string.round3_view_result), color = colors.accent, style = matchingTextStyle(14, 650))
                }
            }
        }
        // Last, so that the scrolling content cannot cover it on a low screen.
        Box(Modifier.padding(horizontal = 22.dp, vertical = 14.dp)) { MatchingBackButton(onExit, close = true) }
    }
}

@Composable
private fun MatchingMascot(size: Int, framed: Boolean = false) {
    val colors = matchingColors
    Box(
        Modifier.size(size.dp).then(
            if (framed) Modifier.background(colors.surface, CircleShape)
                .border(1.5.dp, colors.border, CircleShape) else Modifier,
        ),
        contentAlignment = Alignment.Center,
    ) {
        val resources = LocalContext.current.resources
        val owl = remember(resources) {
            resources.openRawResource(R.raw.round3_figma_owla).bufferedReader().use { reader ->
                val bytes = Base64.decode(reader.readLine(), Base64.DEFAULT)
                val original = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                original?.let {
                    val outline = PathParser().parsePathString(reader.readLine()).toPath().asAndroidPath()
                    val bounds = RectF().also { rect -> outline.computeBounds(rect, true) }
                    val crop = Bitmap.createBitmap(
                        ceil(bounds.width()).toInt(), ceil(bounds.height()).toInt(), Bitmap.Config.ARGB_8888,
                    )
                    BitmapCanvas(crop).apply {
                        translate(-bounds.left, -bounds.top)
                        clipPath(outline)
                        drawBitmap(original, 0f, 0f, Paint(Paint.ANTI_ALIAS_FLAG))
                    }
                    crop.asImageBitmap()
                }
            }
        }
        val modifier = Modifier.fillMaxSize(if (framed) 0.70f else 0.96f)
        if (owl == null) Image(painterResource(R.drawable.owla_mascot), null, modifier)
        else Image(owl, null, modifier)
    }
}
