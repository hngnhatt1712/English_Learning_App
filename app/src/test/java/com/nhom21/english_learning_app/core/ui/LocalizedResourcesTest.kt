package com.nhom21.english_learning_app.core.ui

import java.io.File
import java.io.InputStream
import javax.xml.XMLConstants
import javax.xml.parsers.DocumentBuilderFactory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.w3c.dom.Element
import org.w3c.dom.Node

class LocalizedResourcesTest {
    @get:Rule
    val temporaryFolder = TemporaryFolder()

    @Test
    fun vietnameseResourcesMatchEnglishResources() {
        val resources = listOf(File("src/main/res"), File("app/src/main/res"))
            .firstOrNull { it.isDirectory } ?: error("Android resources were not found")
        val problems = validate(resources)
        assertTrue(problems.joinToString("\n"), problems.isEmpty())
    }

    @Test
    fun detectsMissingTranslationWrongParameterTypeAndVietnameseInEnglish() {
        val resources = temporaryFolder.newFolder("res")
        val english = File(resources, "values").apply { mkdir() }.resolve("test_strings.xml")
        val vietnamese = File(resources, "values-vi").apply { mkdir() }.resolve("test_strings.xml")
        val englishText = """<resources><string name="days">%1${'$'}d days</string></resources>"""
        val vietnameseText = """<resources><string name="days">%1${'$'}d ngày</string></resources>"""
        english.writeText(englishText)
        vietnamese.writeText(vietnameseText)
        assertEquals(emptyList<String>(), validate(resources))

        vietnamese.writeText("<resources/>")
        assertEquals(listOf("Missing Vietnamese translation: days"), validate(resources))

        vietnamese.writeText(vietnameseText.replace("%1\$d", "%1\$s"))
        assertEquals(listOf("Wrong format arguments: days"), validate(resources))

        vietnamese.writeText(vietnameseText)
        english.writeText(englishText.replace("days</string>", "ngày</string>"))
        assertTrue("Vietnamese text in English resource: days" in validate(resources))
    }

    private fun validate(resources: File): List<String> = buildList {
        val english = readResources(resources.resolve("values"))
        val vietnamese = readResources(resources.resolve("values-vi"))
        for ((name, source) in english) {
            if (vietnameseMarks.containsMatchIn(source.text)) {
                add("Vietnamese text in English resource: $name")
            }
            if (!source.translatable) continue
            val translation = vietnamese[name]
            if (translation == null) {
                add("Missing Vietnamese translation: $name")
                continue
            }
            if (source.quantities != null || translation.quantities != null) {
                if (source.quantities?.keys != setOf("one", "other") ||
                    translation.quantities?.keys != setOf("other")
                ) {
                    add("Wrong plural quantities: $name")
                    continue
                }
                val other = source.quantities.getValue("other")
                val oneArguments = arguments(source.quantities.getValue("one"))
                val otherArguments = arguments(other)
                val vietnameseOther = translation.quantities.getValue("other")
                if (oneArguments.any { it !in otherArguments } || otherArguments != arguments(vietnameseOther)) {
                    add("Wrong plural format arguments: $name")
                }
                checkIdentical(name, other, vietnameseOther)
            } else {
                if (arguments(source.text) != arguments(translation.text)) {
                    add("Wrong format arguments: $name")
                }
                checkIdentical(name, source.text, translation.text)
            }
        }
        for (name in vietnamese.keys) {
            if (english[name]?.translatable != true) add("Unexpected Vietnamese translation: $name")
        }
    }

    private fun MutableList<String>.checkIdentical(name: String, english: String, vietnamese: String) {
        if (english.trim() == vietnamese.trim() && name !in sharedText) {
            add("Identical localized text requires a reason: $name")
        }
    }

    private fun readResources(folder: File): Map<String, Resource> = buildMap {
        val factory = DocumentBuilderFactory.newInstance().apply {
            setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true)
            setFeature("http://apache.org/xml/features/disallow-doctype-decl", true)
        }
        val builder = factory.newDocumentBuilder()
        for (file in folder.listFiles().orEmpty().filter { it.extension == "xml" }.sorted()) {
            val document = file.inputStream().use { input: InputStream -> builder.parse(input) }
            for (element in document.documentElement.elements()) {
                val name = element.getAttribute("name")
                val text = element.textContent
                val translatable = element.getAttribute("translatable") != "false"
                val resource = when (element.tagName) {
                    "string" -> Resource(text, translatable)
                    "plurals" -> Resource(text, translatable, element.elements().associate { item ->
                        item.getAttribute("quantity") to item.textContent
                    })
                    else -> continue
                }
                check(put(name, resource) == null) { "Duplicate resource $name in $folder" }
            }
        }
    }

    private fun Element.elements(): List<Element> = (0 until childNodes.length).mapNotNull { index ->
        val node: Node = childNodes.item(index)
        node as? Element
    }

    private fun arguments(text: String): List<Pair<Int, Char>> {
        var nextUnindexedArgument = 1
        return formatTokens.findAll(text).mapNotNull { match ->
            val conversion = match.groupValues[2].first()
            if (conversion == '%' || conversion == 'n') null
            else (match.groupValues[1].toIntOrNull() ?: nextUnindexedArgument++) to conversion.lowercaseChar()
        }.sortedWith(compareBy({ it.first }, { it.second })).toList()
    }

    private data class Resource(
        val text: String,
        val translatable: Boolean,
        val quantities: Map<String, String>? = null,
    )

    private companion object {
        val vietnameseMarks = Regex(
            "[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]",
            RegexOption.IGNORE_CASE,
        )
        val formatTokens = Regex("""%(?:(\d+)\$)?[-#+ 0,(<]*\d*(?:\.\d+)?([a-zA-Z%])""")
        val sharedText = setOf(
            "auth_email", // Standard label in both languages.
        )
    }
}
