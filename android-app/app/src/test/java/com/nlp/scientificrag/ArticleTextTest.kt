package com.nlp.scientificrag

import com.google.gson.FieldNamingPolicy
import com.google.gson.GsonBuilder
import java.io.File
import org.junit.Assert.*
import org.junit.Test

class ArticleTextTest {
    @Test fun languageAndSearchAreCombinedIncludingLegacyEnglishPapers() {
        val papers = listOf(
            Paper("ru", "Русская статья BERTScore", abstract = "Качество текстов", language = "ru"),
            Paper("en", "English BERTScore paper", language = null),
            Paper("other", "Other paper", language = "de")
        )
        assertEquals(listOf("ru"), filterPapers(papers, "  bertscore  качество ", "ru").map { it.id })
        assertEquals(listOf("en"), filterPapers(papers, "BERTSCORE", "en").map { it.id })
        assertEquals(3, filterPapers(papers, "   ", "").size)
        assertTrue(filterPapers(papers, "Качество", "en").isEmpty())
        assertEquals("ru", papers.first().copy(language = " RU ").articleLanguage())
    }

    @Test fun pdfMetadataIsCollapsedAndHeadingsAreNotRepeatedPerParagraph() {
        val paper = Paper("ru", "Статья", paragraphs = listOf(
            Paragraph("title", "PDF, страница 1", "Статья*"),
            Paragraph("doi", "PDF, страница 1", "DOI: 10.123/test"),
            Paragraph("authors", "PDF, страница 1", "Автор, ORCID: 1234"),
            Paragraph("abstract", "PDF, страница 1", "Аннотация. Краткое описание."),
            Paragraph("intro", "PDF, страница 2", "1. Введение Здесь начинается исследование."),
            Paragraph("body", "PDF, страница 2", "Второй абзац."),
            Paragraph("title2", "PDF, страница 3", "Статья")
        ))
        val article = readingArticle(paper)
        assertEquals(setOf("title", "doi", "authors", "title2"), article.details.map { it.id }.toSet())
        assertEquals(listOf("Аннотация", "1. Введение"), article.blocks.filter { it.heading }.map { it.text })
        assertEquals("Здесь начинается исследование.", article.blocks.first { !it.heading && "intro" in it.paragraphIds }.text)
        assertTrue(article.blocks.none { it.text.contains("PDF, страница") })
        assertEquals(paper.paragraphs.map { it.id }.toSet(),
            (article.details.map { it.id } + article.blocks.flatMap { it.paragraphIds }).toSet())
    }

    @Test fun physicalLinesReflowAndCitationsStillFindTheMergedParagraph() {
        val paper = Paper("lines", "Статья", paragraphs = listOf(
            Paragraph("p0", "Полный текст", "Введение"),
            Paragraph("p1", "Полный текст", "На фоне роста числа случаев"),
            Paragraph("p2", "Полный текст", "заболеваний актуально изучение"),
            Paragraph("p3", "Полный текст", "структуры сосудов."),
            Paragraph("p4", "Полный текст", "Материал и методы"),
            Paragraph("p5", "Полный текст", "Материал был получен для исследования.")
        ))
        val article = readingArticle(paper)
        val merged = article.blocks.single { "p2" in it.paragraphIds }
        assertEquals("На фоне роста числа случаев заболеваний актуально изучение структуры сосудов.", merged.text)
        assertEquals(listOf("p1", "p2", "p3"), merged.paragraphIds)
        assertEquals(2, article.blocks.count { it.heading })
        assertEquals(paper.paragraphs.map { it.id }.toSet(), article.blocks.flatMap { it.paragraphIds }.toSet())
    }

    @Test fun structuredSectionsAppearOnceAndScientificTextIsPreserved() {
        val paper = Paper("en", "Paper", paragraphs = listOf(
            Paragraph("p1", "Methods", "The encoder-decoder scores 0.95 [2]."),
            Paragraph("p2", "Methods", "A second paragraph."),
            Paragraph("p3", "Results", "F1 = 0.81; p < 0.05.")
        ))
        val article = readingArticle(paper)
        assertEquals(listOf("Methods", "Results"), article.blocks.filter { it.heading }.map { it.text })
        assertEquals(paper.paragraphs.map { it.text }, article.blocks.filterNot { it.heading }.map { it.text })
    }

    @Test fun whitespaceAndSoftHyphensAreCleanedWithoutInventingContent() {
        assertEquals("Научный текст без переносов.", readableText("  Научный\u00a0текст\nбез пере\u00adносов. "))
        assertEquals("метрика BERTScore", readableText("метрика\nBERTScore"))
        assertEquals("энкодер-декодер", readableText("энкодер-\nдекодер"))
        assertTrue(readingArticle(Paper("empty", "Empty")).blocks.isEmpty())
    }

    @Test fun currentLibraryPreservesAllCitationTargetsAcrossBothLanguages() {
        val corpusFile = generateSequence(File(requireNotNull(System.getProperty("user.dir")))) { it.parentFile }
            .map { File(it, "data/corpus.json") }.firstOrNull { it.isFile }
        assertNotNull("The packaged article corpus must be available", corpusFile)
        val gson = GsonBuilder().setFieldNamingPolicy(FieldNamingPolicy.LOWER_CASE_WITH_UNDERSCORES).create()
        val papers = gson.fromJson(corpusFile!!.readText(Charsets.UTF_8), Corpus::class.java).papers
        assertTrue(filterPapers(papers, "", "ru").isNotEmpty())
        assertTrue(filterPapers(papers, "", "en").isNotEmpty())
        assertEquals(papers.size, filterPapers(papers, "", "ru").size + filterPapers(papers, "", "en").size)
        papers.forEach { paper ->
            val article = readingArticle(paper)
            val originalIds = paper.paragraphs.filter { readableText(it.text).isNotBlank() }.map { it.id }.toSet()
            val visibleIds = (article.details.map { it.id } + article.blocks.flatMap { it.paragraphIds }).toSet()
            assertEquals("Missing citation target in ${paper.id}", originalIds, visibleIds)
            assertTrue("No reading text for ${paper.id}", article.blocks.any { !it.heading })
        }
    }

    private data class Corpus(val papers: List<Paper>)
}
