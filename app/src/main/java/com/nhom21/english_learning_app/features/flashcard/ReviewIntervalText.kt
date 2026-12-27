package com.nhom21.english_learning_app.features.flashcard

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.nhom21.english_learning_app.R
import com.nhom21.english_learning_app.domain.model.ReviewInterval

@Composable
internal fun ReviewInterval.label(): String = when (this) {
    ReviewInterval.Today -> stringResource(R.string.flashcard_interval_today)
    is ReviewInterval.Days -> pluralStringResource(R.plurals.flashcard_interval_days, count, count)
    is ReviewInterval.Months -> pluralStringResource(R.plurals.flashcard_interval_months, count, count)
    is ReviewInterval.Years -> pluralStringResource(R.plurals.flashcard_interval_years, count, count)
}

/** What TalkBack reads for a rating button, in one sentence. */
@Composable
internal fun ReviewInterval.spokenWith(rating: String): String =
    if (this == ReviewInterval.Today) stringResource(R.string.flashcard_rating_due_today, rating)
    else stringResource(R.string.flashcard_rating_due_later, rating, label())
