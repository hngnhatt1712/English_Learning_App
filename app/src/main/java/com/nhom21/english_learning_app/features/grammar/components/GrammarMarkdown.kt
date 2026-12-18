package com.nhom21.english_learning_app.features.grammar.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.produceState
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.ui.theme.OwlaType
import com.nhom21.english_learning_app.ui.theme.PracticePalette
import com.nhom21.english_learning_app.ui.theme.practiceColors
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.commonmark.node.BlockQuote
import org.commonmark.node.Code
import org.commonmark.node.Emphasis
import org.commonmark.node.FencedCodeBlock
import org.commonmark.node.HardLineBreak
import org.commonmark.node.Heading
import org.commonmark.node.HtmlBlock
import org.commonmark.node.HtmlInline
import org.commonmark.node.IndentedCodeBlock
import org.commonmark.node.ListBlock
import org.commonmark.node.Node
import org.commonmark.node.OrderedList
import org.commonmark.node.SoftLineBreak
import org.commonmark.node.StrongEmphasis
import org.commonmark.node.Text as MarkdownText
import org.commonmark.node.ThematicBreak
import org.commonmark.parser.Parser

@Composable
internal fun GrammarMarkdown(markdown: String, highlightEmphasis: Boolean) {
    val colors = practiceColors()
    val highlight = if (highlightEmphasis) lerp(colors.surface, PracticePalette.PrimaryFace, 0.24f)
    else Color.Unspecified
    key(markdown, highlight) {
        val blocks by produceState<List<GrammarMarkdownBlock>?>(null) {
            value = withContext(Dispatchers.Default) { parseGrammarMarkdown(markdown, highlight) }
        }
        val content = blocks
        if (content != null) {
            if (content.isEmpty()) {
                Text(stringResource(R.string.grammar_detail_content_empty), color = colors.ink, style = OwlaType.body)
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    content.forEach { block ->
                        val inset = (block.indent.coerceAtMost(3) * 12).dp
                        if (block.divider) {
                            HorizontalDivider(Modifier.padding(start = inset), color = colors.border)
                        } else {
                            Row(
                                Modifier.fillMaxWidth().padding(start = inset).semantics(mergeDescendants = true) {
                                    if (block.heading) heading()
                                },
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                block.marker?.let { Text(it, color = colors.ink, style = OwlaType.body) }
                                Text(
                                    text = block.text,
                                    modifier = Modifier.weight(1f),
                                    color = colors.ink,
                                    style = if (block.heading) OwlaType.h2 else OwlaType.body,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

internal data class GrammarMarkdownBlock(
    val text: AnnotatedString = AnnotatedString(""),
    val heading: Boolean = false,
    val marker: String? = null,
    val indent: Int = 0,
    val divider: Boolean = false,
)

private val grammarParser = Parser.builder().build()
private val codeStyle = SpanStyle(fontFamily = FontFamily.Monospace)

internal fun parseGrammarMarkdown(
    markdown: String,
    highlight: Color = Color.Unspecified,
): List<GrammarMarkdownBlock> {
    if (markdown.isBlank()) return emptyList()
    val document = grammarParser.parse(markdown)
    return buildList {
        document.children().forEach { appendBlock(it, highlight, indent = 0) }
    }
}

private fun MutableList<GrammarMarkdownBlock>.appendBlock(
    node: Node,
    highlight: Color,
    indent: Int,
    marker: String? = null,
) {
    when (node) {
        is ListBlock -> {
            val ordered = node as? OrderedList
            node.children().forEachIndexed { index, item ->
                val label = if (ordered == null) "•" else {
                    ((ordered.markerStartNumber ?: 1) + index).toString() + (ordered.markerDelimiter ?: ".")
                }
                val first = item.firstChild
                val standaloneMarker = first == null || first is ListBlock || first is BlockQuote || first is ThematicBreak
                if (standaloneMarker) add(GrammarMarkdownBlock(marker = label, indent = indent))
                item.children().forEachIndexed { childIndex, child ->
                    if (childIndex == 0 && !standaloneMarker) appendBlock(child, highlight, indent, label)
                    else appendBlock(child, highlight, indent + 1)
                }
            }
        }
        is BlockQuote -> node.children().forEach { appendBlock(it, highlight, indent + 1) }
        is ThematicBreak -> add(GrammarMarkdownBlock(indent = indent, divider = true))
        else -> {
            val text = buildAnnotatedString {
                when (node) {
                    is FencedCodeBlock -> withStyle(codeStyle) { append(node.literal.trimEnd('\n')) }
                    is IndentedCodeBlock -> withStyle(codeStyle) { append(node.literal.trimEnd('\n')) }
                    is HtmlBlock -> append(node.literal)
                    else -> node.children().forEach { appendInline(it, highlight) }
                }
            }
            if (text.isNotBlank() || marker != null) {
                add(GrammarMarkdownBlock(text, node is Heading, marker, indent))
            }
        }
    }
}

private fun AnnotatedString.Builder.appendInline(node: Node, highlight: Color) {
    when (node) {
        is MarkdownText -> append(node.literal)
        is StrongEmphasis -> withStyle(SpanStyle(fontWeight = FontWeight.Bold, background = highlight)) {
            node.children().forEach { appendInline(it, highlight) }
        }
        is Emphasis -> withStyle(SpanStyle(fontStyle = FontStyle.Italic)) {
            node.children().forEach { appendInline(it, highlight) }
        }
        is Code -> withStyle(codeStyle) { append(node.literal) }
        is SoftLineBreak, is HardLineBreak -> append('\n')
        is HtmlInline -> append(node.literal)
        else -> node.children().forEach { appendInline(it, highlight) }
    }
}

private fun Node.children(): Sequence<Node> = generateSequence(firstChild) { it.next }
