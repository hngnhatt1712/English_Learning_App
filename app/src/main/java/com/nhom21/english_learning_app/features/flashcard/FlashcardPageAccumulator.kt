package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.domain.model.FlashcardPage

/** A bounded local preload. Matching metadata does not imply a transactional server snapshot. */
internal class FlashcardPageAccumulator<T>(private val id: (T) -> String) {
    companion object {
        const val MAX_PAGES = 100
        const val MAX_ITEMS = 10_000
    }
    private var total: Int? = null
    private var pages = 0
    private var limit = 0
    private val values = linkedMapOf<String, T>()
    val items: List<T> get() = values.values.toList()

    /** Invalid/changing metadata, missing pages, and stalled/duplicate-only pages require a fresh GET plan. */
    fun accept(requestedPage: Int, data: FlashcardPage<T>): Boolean {
        if (data.page != requestedPage || data.limit !in 1..100 || data.total !in 0..MAX_ITEMS ||
            data.totalPages !in 0..MAX_PAGES || data.items.size > data.limit) return false
        if (total == null) {
            total = data.total; pages = data.totalPages; limit = data.limit
        } else if (total != data.total || pages != data.totalPages || limit != data.limit) return false
        if (data.total == 0) return requestedPage == 1 && data.items.isEmpty() && pages <= 1
        if (pages == 0 || requestedPage > pages || data.items.isEmpty()) return false
        val previous = values.size
        data.items.forEach { values.putIfAbsent(id(it), it) }
        if (values.size == previous || values.size > data.total) return false
        return requestedPage != pages || values.size == data.total
    }

    fun finished(page: Int): Boolean = total == 0 || page == pages
}
