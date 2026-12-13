package com.nlp.scientificrag

import java.util.Locale

/** Presentation only: the indexed paragraphs and their citation IDs stay unchanged. */
data class ReadingBlock(val text: String, val paragraphIds: List<String>, val heading: Boolean = false)
data class ReadingArticle(val details: List<Paragraph>, val blocks: List<ReadingBlock>)

fun Paper.articleLanguage(): String = language?.trim()?.lowercase(Locale.ROOT)
    ?.takeIf { it.isNotEmpty() } ?: "en"

fun filterPapers(papers: List<Paper>, query: String, language: String): List<Paper> {
    val words = query.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }
    return papers.filter { paper ->
        (language.isEmpty() || paper.articleLanguage() == language) &&
            words.all { (paper.title + " " + paper.abstract).contains(it, ignoreCase = true) }
    }
}

fun readableText(value: String?): String = value.orEmpty()
    .replace("\u00ad", "")
    .replace(Regex("([\\p{L}])([-‐])\\s*\\n\\s*([\\p{Ll}])"), "$1$2$3")
    .replace(Regex("[\\s\\u00a0]+"), " ")
    .trim()

private val genericSection = Regex("(?i)(PDF,?\\s*страница\\s*\\d+|Полный текст)")
private val numberedHeading = Regex("^\\d+(?:\\.\\d+)*\\.?\\s+\\p{L}.*")
private val listStart = Regex("^(?:[•●▪–—-]\\s+|\\(?\\d+[)\\]]\\s+|[а-яa-z][)\\]]\\s+).*")
private val shortHeadings = setOf(
    "аннотация", "abstract", "введение", "introduction", "обзор литературы", "related work",
    "материалы и методы", "материал и методы", "методы", "методика", "методика исследования",
    "цель исследования", "результаты", "результаты исследования", "результаты и обсуждение",
    "обсуждение", "заключение", "выводы", "conclusion", "conclusions", "discussion",
    "благодарности", "список литературы", "литература", "references", "финансирование"
)
private val inlineHeading = Regex(
    "^(\\d+(?:\\.\\d+)*\\.?\\s+(?:Введение|Обзор литературы|Заключение|Выводы|" +
        "Результаты и обсуждение|Результаты|Обсуждение))\\s+(.+)$",
    RegexOption.IGNORE_CASE
)
private val abstractPrefix = Regex("^(Аннотация|Abstract)[.:]\\s*(.*)$", RegexOption.IGNORE_CASE)

private fun isHeading(text: String): Boolean =
    text.trimEnd('.', ':').lowercase(Locale.ROOT) in shortHeadings ||
        (text.length <= 130 && text.split(' ').size <= 15 && numberedHeading.matches(text) &&
            !text.endsWith('.') && !text.contains(Regex("[;=]")))

fun readingArticle(paper: Paper): ReadingArticle {
    val details = mutableListOf<Paragraph>()
    val blocks = mutableListOf<ReadingBlock>()
    val abstractAt = paper.paragraphs.indexOfFirst { abstractPrefix.containsMatchIn(readableText(it.text)) }
    var previousSection = ""
    var pendingText = ""
    val pendingIds = mutableListOf<String>()

    fun flush() {
        if (pendingText.isNotBlank()) blocks += ReadingBlock(pendingText, pendingIds.toList())
        pendingText = ""
        pendingIds.clear()
    }

    paper.paragraphs.forEachIndexed { index, paragraph ->
        val text = readableText(paragraph.text)
        if (text.isBlank()) return@forEachIndexed
        val section = readableText(paragraph.section)
        val pdf = section.startsWith("PDF", ignoreCase = true)
        val titleCopy = text.trimEnd('*', ' ') == readableText(paper.title)
        val runningHeader = pdf && text.length < 380 &&
            (text.contains("Trudy ISP RAN/Proc. ISP RAS") || text.contains("Труды ИСП РАН, том")) &&
            !text.startsWith("Для цитирования") && !text.startsWith("For citation")
        if (titleCopy || (pdf && abstractAt >= 0 && index < abstractAt) || runningHeader) {
            flush()
            details += paragraph.copy(text = text)
            return@forEachIndexed
        }

        if (section.isNotBlank() && !genericSection.matches(section) && section != previousSection) {
            flush()
            blocks += ReadingBlock(section.replace(" ::: ", " · "), listOf(paragraph.id), heading = true)
        }
        previousSection = section

        val abstract = abstractPrefix.matchEntire(text)
        val inline = inlineHeading.matchEntire(text)
        if (abstract != null || inline != null || isHeading(text)) {
            flush()
            val match = abstract ?: inline
            val heading = match?.groupValues?.get(1) ?: text
            // A structured source already provides the same heading above the paragraph.
            if (blocks.lastOrNull()?.let { it.heading && it.text.equals(heading, ignoreCase = true) } != true) {
                blocks += ReadingBlock(heading, listOf(paragraph.id), heading = true)
            }
            match?.groupValues?.get(2)?.takeIf { it.isNotBlank() }?.let {
                blocks += ReadingBlock(it, listOf(paragraph.id))
            }
        } else if (section.equals("Полный текст", ignoreCase = true)) {
            // This source stores physical PDF lines as separate paragraphs. Reflow them
            // into readable paragraphs while retaining every original citation ID.
            if (listStart.matches(text) ||
                (pendingText.length >= 300 && pendingText.lastOrNull() in listOf('.', '!', '?', '…') &&
                    text.first().isUpperCase())) flush()
            pendingText = when {
                pendingText.isEmpty() -> text
                pendingText.endsWith('-') && text.first().isLowerCase() -> pendingText + text
                else -> "$pendingText $text"
            }
            pendingIds += paragraph.id
        } else {
            flush()
            blocks += ReadingBlock(text, listOf(paragraph.id))
        }
    }
    flush()
    return ReadingArticle(details, blocks)
}
