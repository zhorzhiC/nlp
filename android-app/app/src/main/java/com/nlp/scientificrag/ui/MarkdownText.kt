package com.nlp.scientificrag.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import org.commonmark.ext.gfm.tables.TableBlock
import org.commonmark.ext.gfm.tables.TableCell
import org.commonmark.ext.gfm.tables.TableHead
import org.commonmark.ext.gfm.tables.TableRow
import org.commonmark.ext.gfm.tables.TablesExtension
import org.commonmark.node.BlockQuote
import org.commonmark.node.BulletList
import org.commonmark.node.Code
import org.commonmark.node.Document
import org.commonmark.node.Emphasis
import org.commonmark.node.FencedCodeBlock
import org.commonmark.node.HardLineBreak
import org.commonmark.node.HtmlInline
import org.commonmark.node.Heading
import org.commonmark.node.Image
import org.commonmark.node.IndentedCodeBlock
import org.commonmark.node.Link
import org.commonmark.node.ListItem
import org.commonmark.node.Node
import org.commonmark.node.OrderedList
import org.commonmark.node.Paragraph
import org.commonmark.node.SoftLineBreak
import org.commonmark.node.StrongEmphasis
import org.commonmark.node.Text as MarkdownTextNode
import org.commonmark.node.ThematicBreak
import org.commonmark.parser.Parser

@Composable
fun MarkdownText(
    markdown: String,
    color: Color,
    modifier: Modifier = Modifier
) {
    val parser = remember {
        Parser.builder()
            .extensions(listOf(TablesExtension.create()))
            .build()
    }
    val document = remember(markdown) { parser.parse(markdown) }

    SelectionContainer {
        Column(
            modifier = modifier,
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            RenderMarkdownChildren(
                parent = document,
                color = color
            )
        }
    }
}

@Composable
private fun RenderMarkdownChildren(
    parent: Node,
    color: Color
) {
    parent.children().forEach { child ->
        RenderMarkdownBlock(
            node = child,
            color = color
        )
    }
}

@Composable
private fun RenderMarkdownBlock(
    node: Node,
    color: Color
) {
    when (node) {
        is Paragraph -> InlineMarkdownText(
            node = node,
            color = color,
            style = MaterialTheme.typography.bodyLarge
        )

        is Heading -> InlineMarkdownText(
            node = node,
            color = color,
            style = when (node.level) {
                1 -> MaterialTheme.typography.titleLarge
                2 -> MaterialTheme.typography.titleMedium
                else -> MaterialTheme.typography.titleSmall
            }
        )

        is BulletList -> MarkdownList(
            node = node,
            color = color,
            ordered = false
        )

        is OrderedList -> MarkdownList(
            node = node,
            color = color,
            ordered = true,
            startNumber = node.markerStartNumber
        )

        is FencedCodeBlock -> CodeBlock(node.literal)
        is IndentedCodeBlock -> CodeBlock(node.literal)

        is BlockQuote -> BlockQuoteBlock(
            node = node,
            color = color
        )

        is TableBlock -> MarkdownTable(
            node = node,
            color = color
        )

        is ThematicBreak -> HorizontalDivider(color = MaterialTheme.colorScheme.outline.copy(alpha = 0.42f))
        is Document -> RenderMarkdownChildren(parent = node, color = color)
        else -> {
            if (node.firstChild != null) {
                InlineMarkdownText(
                    node = node,
                    color = color,
                    style = MaterialTheme.typography.bodyLarge
                )
            }
        }
    }
}

@Composable
private fun InlineMarkdownText(
    node: Node,
    color: Color,
    style: TextStyle,
    modifier: Modifier = Modifier
) {
    val linkColor = MaterialTheme.colorScheme.primary
    val codeBackground = MaterialTheme.colorScheme.surfaceVariant
    val annotatedText = remember(node, color, linkColor, codeBackground) {
        buildAnnotatedString {
            appendInlineMarkdown(
                node = node,
                linkColor = linkColor,
                codeBackground = codeBackground
            )
        }
    }

    Text(
        text = annotatedText,
        modifier = modifier,
        style = style.copy(color = color)
    )
}

@Composable
private fun MarkdownList(
    node: Node,
    color: Color,
    ordered: Boolean,
    startNumber: Int = 1
) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        var itemNumber = startNumber
        node.children().filterIsInstance<ListItem>().forEach { item ->
            Row {
                Text(
                    text = if (ordered) "${itemNumber++}." else "•",
                    color = color.copy(alpha = 0.72f),
                    style = MaterialTheme.typography.bodyLarge,
                    modifier = Modifier.width(26.dp)
                )
                Column(
                    modifier = Modifier.weight(1f),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    RenderMarkdownChildren(
                        parent = item,
                        color = color
                    )
                }
            }
        }
    }
}

@Composable
private fun CodeBlock(code: String) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(8.dp),
        modifier = Modifier.horizontalScroll(rememberScrollState())
    ) {
        Text(
            text = code.trimEnd(),
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            style = MaterialTheme.typography.bodyMedium.copy(fontFamily = FontFamily.Monospace),
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp)
        )
    }
}

@Composable
private fun BlockQuoteBlock(
    node: BlockQuote,
    color: Color
) {
    Row {
        Spacer(
            modifier = Modifier
                .width(3.dp)
                .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.62f))
        )
        Column(
            modifier = Modifier.padding(start = 12.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            RenderMarkdownChildren(
                parent = node,
                color = color.copy(alpha = 0.82f)
            )
        }
    }
}

@Composable
private fun MarkdownTable(
    node: TableBlock,
    color: Color
) {
    Column(
        modifier = Modifier
            .horizontalScroll(rememberScrollState())
            .background(MaterialTheme.colorScheme.outline.copy(alpha = 0.22f))
            .padding(1.dp)
    ) {
        node.children().forEach { section ->
            section.children().filterIsInstance<TableRow>().forEach { row ->
                Row {
                    row.children().filterIsInstance<TableCell>().forEach { cell ->
                        val header = section is TableHead
                        Surface(
                            color = if (header) {
                                MaterialTheme.colorScheme.surfaceVariant
                            } else {
                                MaterialTheme.colorScheme.surface
                            },
                            modifier = Modifier
                                .padding(0.5.dp)
                                .widthIn(min = 120.dp, max = 240.dp)
                        ) {
                            InlineMarkdownText(
                                node = cell,
                                color = color,
                                style = MaterialTheme.typography.bodyMedium.copy(
                                    fontWeight = if (header) FontWeight.SemiBold else FontWeight.Normal
                                ),
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp)
                            )
                        }
                    }
                }
            }
        }
    }
}

internal fun AnnotatedString.Builder.appendInlineMarkdown(
    node: Node,
    linkColor: Color,
    codeBackground: Color
) {
    when (node) {
        is MarkdownTextNode -> append(node.literal)
        is SoftLineBreak -> append('\n')
        is HardLineBreak -> append('\n')
        is HtmlInline -> if (node.literal.matches(Regex("(?i)<br\\s*/?>"))) append('\n')
        is Code -> withStyle(
            SpanStyle(
                fontFamily = FontFamily.Monospace,
                background = codeBackground
            )
        ) {
            append(node.literal)
        }
        is Emphasis -> withStyle(SpanStyle(fontStyle = FontStyle.Italic)) {
            appendInlineChildren(node, linkColor, codeBackground)
        }
        is StrongEmphasis -> withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) {
            appendInlineChildren(node, linkColor, codeBackground)
        }
        is Link -> {
            withLink(
                LinkAnnotation.Url(
                    url = node.destination,
                    styles = TextLinkStyles(
                        style = SpanStyle(
                            color = linkColor,
                            textDecoration = TextDecoration.Underline
                        )
                    )
                )
            ) {
                appendInlineChildren(node, linkColor, codeBackground)
            }
        }
        is Image -> {
            append("[")
            appendInlineChildren(node, linkColor, codeBackground)
            append("]")
        }
        else -> appendInlineChildren(node, linkColor, codeBackground)
    }
}

private fun AnnotatedString.Builder.appendInlineChildren(
    node: Node,
    linkColor: Color,
    codeBackground: Color
) {
    node.children().forEach { child ->
        appendInlineMarkdown(
            node = child,
            linkColor = linkColor,
            codeBackground = codeBackground
        )
    }
}

private fun Node.children(): Sequence<Node> = sequence {
    var child = firstChild
    while (child != null) {
        yield(child)
        child = child.next
    }
}
