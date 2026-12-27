package com.nhom21.english_learning_app.features.round

/** Score marks from api-contract.md section 9.1, one star each. */
internal val RoundStarMarks = listOf(70, 80, 100)

/**
 * Provisional stars for the run in progress, from answers the server already graded.
 *
 * Display only (contract 9.1): it is never sent, and the submit result replaces it. The comparison
 * uses integers like the backend, so a score just under a mark is never rounded up.
 */
internal fun provisionalStars(correctUnits: Int, totalUnits: Int): Int =
    if (totalUnits <= 0) 0 else RoundStarMarks.count { correctUnits.toLong() * 100 >= totalUnits.toLong() * it }
