package com.nhom21.english_learning_app.core.network

import kotlinx.serialization.Serializable

/** Pagination metadata is supplied by the server (api-contract section 2.5). */
@Serializable
data class PaginatedData<T>(
    val items: List<T>,
    val total: Int,
    val page: Int,
    val limit: Int,
    val totalPages: Int,
)
