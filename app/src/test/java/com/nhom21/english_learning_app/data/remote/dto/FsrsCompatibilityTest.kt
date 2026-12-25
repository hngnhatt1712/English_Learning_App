package com.nhom21.english_learning_app.data.remote.dto

import com.nhom21.english_learning_app.FsrsFixtures.data
import com.nhom21.english_learning_app.FsrsFixtures.json
import com.nhom21.english_learning_app.FsrsFixtures.read
import com.nhom21.english_learning_app.core.network.ApiResponse
import com.nhom21.english_learning_app.core.network.PaginatedData
import com.nhom21.english_learning_app.data.remote.mapper.asProbability
import com.nhom21.english_learning_app.data.remote.mapper.toDomain
import com.nhom21.english_learning_app.data.remote.mapper.toDto
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import com.nhom21.english_learning_app.domain.model.ReviewedRating
import com.nhom21.english_learning_app.domain.model.SimulatedReviewInput
import com.nhom21.english_learning_app.domain.model.Sm2SimulatedReview
import kotlinx.serialization.SerializationException
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** Older and newer servers, and unusable values, all through the app's own Json configuration. */
class FsrsCompatibilityTest {

    @Test
    fun responsesOfAnOlderBackendStillParse() = assertNewFieldsAreNull { fields, key -> JsonObject(fields - key) }

    @Test
    fun newFieldsMayBePresentButNull() = assertNewFieldsAreNull { fields, key -> JsonObject(fields + (key to JsonNull)) }

    private fun assertNewFieldsAreNull(change: (Map<String, JsonElement>, String) -> JsonObject) {
        fun edited(name: String, vararg keys: String) = edit(json.parseToJsonElement(read(name))) { item ->
            // Only objects that carry an ease factor or a word are flashcard payloads.
            if ("easeFactor" !in item && "word" !in item) item
            else keys.fold(item) { acc, key -> if (key in acc) change(acc, key) else acc }
        }.toString()

        val library = parse<PaginatedData<FlashcardLibraryItemDto>>(
            edited("library-four-levels", "intervalDays", "retrievability", "memoryLevel")).items
        assertEquals(7, library.size)
        library.map { it.toDomain() }.forEach {
            assertNull(it.intervalDays)
            assertNull(it.retrievability)
            assertNull(it.memoryLevel)
        }
        assertEquals("sister", library.first().word)

        val queue = parse<PaginatedData<FlashcardDto>>(
            edited("review-queue", "retrievability", "memoryLevel", "intervalPreview")).items
        assertEquals(6, queue.size)
        queue.map { it.toDomain() }.forEach {
            assertNull(it.retrievability)
            assertNull(it.memoryLevel)
            assertNull(it.intervalPreview)
        }
        assertEquals(listOf(2, 1, 11, 0, 0, 0), queue.map { it.intervalDays })

        val receipt = parse<FlashcardReviewResultDto>(edited("review-good", "memory", "memoryLevel")).toDomain()
        assertNull(receipt.memory)
        assertNull(receipt.memoryLevel)
        assertEquals(2, receipt.intervalDays)
    }

    @Test
    fun unknownMemoryLevelIsUnknownNotNullAndLeavesOtherItemsAlone() {
        val body = read("library-four-levels").replace("\"memoryLevel\": \"fair\"", "\"memoryLevel\": \"brand_new\"")
        val items = parse<PaginatedData<FlashcardLibraryItemDto>>(body).items

        assertEquals(MemoryLevelDto.UNKNOWN, items[3].memoryLevel)
        assertEquals(MemoryLevel.UNKNOWN, items[3].toDomain().memoryLevel)
        val original = data<PaginatedData<FlashcardLibraryItemDto>>("library-four-levels").items
        assertEquals(original.filterIndexed { i, _ -> i != 3 }, items.filterIndexed { i, _ -> i != 3 })
        assertEquals(original[3], items[3].copy(memoryLevel = MemoryLevelDto.FAIR))
    }

    @Test
    fun unknownMemoryLevelIsUnknownInEveryResponseThatHasOne() {
        val queue = parse<PaginatedData<FlashcardDto>>(
            read("review-queue").replace("\"memoryLevel\": \"strong\"", "\"memoryLevel\": \"brand_new\"")).items
        assertEquals(MemoryLevelDto.UNKNOWN, queue[1].memoryLevel)
        assertEquals(MemoryLevelDto.FAIR, queue[2].memoryLevel)

        val receipt = parse<FlashcardReviewResultDto>(read("review-good").replace("\"strong\"", "\"brand_new\""))
        assertEquals(MemoryLevel.UNKNOWN, receipt.toDomain().memoryLevel)
        assertNotNull(receipt.memory)

        val memory = parse<FlashcardMemoryDto>(read("memory-reviewed").replace("\"fair\"", "\"brand_new\""))
        assertEquals(MemoryLevel.UNKNOWN, memory.toDomain().memoryLevel)
    }

    @Test
    fun unknownRatingIsUnknownNotNullAndLeavesOtherItemsAlone() {
        val history = parse<FlashcardMemoryDto>(
            read("memory-just-forgotten").replace("\"rating\": \"good\"", "\"rating\": \"perfect\"")).toDomain().history
        assertEquals(listOf(ReviewedRating.AGAIN, ReviewedRating.UNKNOWN, ReviewedRating.AGAIN), history.map { it.rating })
        assertEquals(1, history[1].intervalDays)

        val simulation = parse<MemorySimulationDto>(
            read("simulate-forgetful").replace("\"rating\": \"again\"", "\"rating\": \"perfect\"")).toDomain()
        val expected = with(ReviewedRating.GOOD) { listOf(ReviewedRating.UNKNOWN, this, this, ReviewedRating.UNKNOWN, this, this) }
        assertEquals(expected, simulation.fsrsReviews.map { it.rating })
        assertEquals(expected, simulation.sm2Reviews.map { it.rating })
    }

    @Test
    fun knownEnumValuesRoundTripAndUnknownCannotBeWritten() {
        assertEquals(listOf("not_reviewed", "forgetting", "fair", "strong", null), MemoryLevelDto.entries.map { it.wireName })
        MemoryLevelDto.entries.filter { it != MemoryLevelDto.UNKNOWN }.forEach {
            assertEquals("\"${it.wireName}\"", json.encodeToString(it))
            assertEquals(it, json.decodeFromString<MemoryLevelDto>("\"${it.wireName}\""))
        }
        ReviewedRatingDto.entries.filter { it != ReviewedRatingDto.UNKNOWN }.forEach {
            assertEquals(it, json.decodeFromString<ReviewedRatingDto>("\"${it.wireName}\""))
        }
        assertThrows(SerializationException::class.java) { json.encodeToString(MemoryLevelDto.UNKNOWN) }
        assertThrows(SerializationException::class.java) { json.encodeToString(ReviewedRatingDto.UNKNOWN) }
        assertTrue(SrsRatingDto.entries.none { it.name == "UNKNOWN" })
    }

    @Test
    fun unknownFieldsAreIgnoredAtEveryLevel() {
        fun withExtra(name: String) = edit(json.parseToJsonElement(read(name))) {
            JsonObject(it + ("addedByNewerServer" to JsonArray(listOf(JsonNull))))
        }.toString()

        assertEquals(data<PaginatedData<FlashcardDto>>("review-queue"), parse<PaginatedData<FlashcardDto>>(withExtra("review-queue")))
        assertEquals(data<FlashcardMemoryDto>("memory-reviewed"), parse<FlashcardMemoryDto>(withExtra("memory-reviewed")))
        assertEquals(data<MemorySimulationDto>("simulate-steady"), parse<MemorySimulationDto>(withExtra("simulate-steady")))
    }

    @Test
    fun retrievabilityOutsideItsRangeIsNullInAllModels() {
        val library = parse<PaginatedData<FlashcardLibraryItemDto>>(
            read("library-four-levels").replace("0.685", "1.0001").replace("0.8998", "-0.1")).items.map { it.toDomain() }
        assertEquals(listOf(null, 1.0, null, null, 1.0, 0.9167, null), library.map { it.retrievability })
        assertEquals(MemoryLevel.FAIR, library[3].memoryLevel)

        val queue = parse<PaginatedData<FlashcardDto>>(read("review-queue").replace("0.685", "68.5")).items.map { it.toDomain() }
        assertEquals(listOf(null, 0.9167, 0.8998, 1.0, null, null), queue.map { it.retrievability })

        val memory = parse<FlashcardMemoryDto>(
            read("memory-reviewed").replace("0.8998", "1.5").replace("0.9095", "-1")).toDomain()
        assertNull(memory.memory!!.retrievability)
        assertEquals(10.96, memory.memory!!.stability, 0.0)
        // The point stays in place; dropping it would hide the problem and shift the curve.
        assertEquals((0..22).toList(), memory.curve.map { it.day })
        assertEquals(listOf(11), memory.curve.filter { it.retrievability == null }.map { it.day })
        assertNull(memory.history.first().predictedRetrievability)
    }

    @Test
    fun probabilityKeepsTheClosedRangeAndRejectsNonFiniteValues() {
        listOf(0.0, 0.5, 1.0).forEach { assertEquals(it, it.asProbability()) }
        listOf(null, -0.0001, 1.0001, Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY).forEach {
            assertNull("$it", it.asProbability())
        }
    }

    @Test
    fun serverOrderIsKeptEvenWhenUnsorted() {
        val dto = data<FlashcardMemoryDto>("memory-reviewed")
        val shuffled = dto.copy(curve = dto.curve.reversed(), history = dto.history.reversed()).toDomain()
        assertEquals((22 downTo 0).toList(), shuffled.curve.map { it.day })
        assertEquals(listOf("2026-12-11T00:12:33Z", "2026-12-13T00:12:34Z"), shuffled.history.map { it.reviewedAt })

        val simulation = data<MemorySimulationDto>("simulate-steady")
        val segments = simulation.fsrs.segments.reversed().map { it.copy(points = it.points.reversed()) }
        val mapped = simulation.copy(fsrs = simulation.fsrs.copy(segments = segments)).toDomain().fsrsSegments
        assertEquals(listOf(59, 13, 2, 0), mapped.map { it.startDay })
        assertEquals(listOf(2, 1, 0), mapped.last().points.map { it.day })
    }

    @Test
    fun sm2WithAnyMissingScheduleFieldIsOutOfRange() {
        val complete = Sm2SimulatedReviewDto(3, ReviewedRatingDto.EASY, 2.5, 6, 9)
        assertEquals(Sm2SimulatedReview.Scheduled(3, ReviewedRating.EASY, 2.5, 6, 9), complete.toDomain())
        listOf(complete.copy(easeFactor = null), complete.copy(intervalDays = null), complete.copy(nextReviewDay = null))
            .forEach { assertEquals(Sm2SimulatedReview.OutOfRange(3, ReviewedRating.EASY), it.toDomain()) }
    }

    @Test
    fun simulationRequestAlwaysHasEveryFieldWithExactNumbers() {
        for (percent in 80..95) {
            val request = MemorySimulationInput(percent, listOf(SimulatedReviewInput(0, FlashcardRating.GOOD))).toDto()
            val retention = "0.$percent".removeSuffix("0")
            assertEquals(
                """{"targetRetention":$retention,"reviews":[{"day":0,"rating":"good"}]}""", json.encodeToString(request))
        }
    }

    private inline fun <reified T> parse(body: String): T =
        requireNotNull(json.decodeFromString<ApiResponse<T>>(body).data)

    /** Applies [change] to every JSON object, innermost first. */
    private fun edit(element: JsonElement, change: (JsonObject) -> JsonObject): JsonElement = when (element) {
        is JsonObject -> change(JsonObject(element.mapValues { edit(it.value, change) }))
        is JsonArray -> JsonArray(element.map { edit(it, change) })
        else -> element
    }
}
