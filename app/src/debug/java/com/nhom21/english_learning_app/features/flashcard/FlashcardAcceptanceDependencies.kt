package com.nhom21.english_learning_app.features.flashcard

import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.data.repository.FlashcardRepository
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent

/** Debug-only instrumentation access to the same authenticated singletons used by the real screens. */
@EntryPoint
@InstallIn(SingletonComponent::class)
interface FlashcardAcceptanceDependencies {
    fun flashcardRepository(): FlashcardRepository
    fun flashcardTokenManager(): TokenManager
}
