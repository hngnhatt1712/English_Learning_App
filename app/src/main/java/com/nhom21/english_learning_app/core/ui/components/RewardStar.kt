package com.nhom21.english_learning_app.core.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.ui.theme.OwlaColors
import com.nhom21.english_learning_app.ui.theme.roundColors

private val StarPoints = listOf(
    0.50f to 0.00f, 0.65f to 0.34f, 1.00f to 0.38f, 0.74f to 0.64f, 0.81f to 1.00f,
    0.50f to 0.82f, 0.19f to 1.00f, 0.26f to 0.64f, 0.00f to 0.38f, 0.35f to 0.34f,
)

@Composable
internal fun RewardStar(
    earned: Boolean,
    modifier: Modifier = Modifier,
    emptyFill: Color = Color.Transparent,
    emptyOutline: Color = roundColors().accentInk,
    halo: Color = Color.Transparent,
) {
    Canvas(
        modifier.drawWithCache {
            val outline = 1.dp.toPx()
            // A halo separates the star from whatever it sits on; it needs its own room inside the bounds.
            val inset = if (halo == Color.Transparent) outline else outline * 2
            val depth = if (earned) (size.height * 0.055f).coerceAtMost(2.dp.toPx()) else 0f
            val width = (size.width - inset * 2).coerceAtLeast(0f)
            val height = (size.height - inset * 2 - depth).coerceAtLeast(0f)
            val path = Path().apply {
                StarPoints.forEachIndexed { index, (x, y) ->
                    if (index == 0) moveTo(inset + x * width, inset + y * height)
                    else lineTo(inset + x * width, inset + y * height)
                }
                close()
            }
            val border = Stroke(width = outline, join = StrokeJoin.Round)
            val face = OwlaColors.SecondaryBase
            val shadow = OwlaColors.SecondaryShadow
            val gloss = Brush.verticalGradient(
                0f to lerp(face, Color.White, 0.53f),
                0.46f to face,
                1f to lerp(face, shadow, 0.30f),
                startY = inset,
                endY = inset + height,
            )
            val haloStroke = Stroke(width = outline * 4, join = StrokeJoin.Round)
            onDrawBehind {
                if (halo != Color.Transparent) drawPath(path, halo, style = haloStroke)
                if (earned) {
                    translate(top = depth) {
                        drawPath(path, shadow)
                        drawPath(path, shadow, style = border)
                    }
                    drawPath(path, gloss)
                    drawPath(path, lerp(face, Color.White, 0.38f), style = border)
                } else {
                    if (emptyFill != Color.Transparent) drawPath(path, emptyFill)
                    drawPath(path, emptyOutline, style = border)
                }
            }
        },
    ) {}
}
