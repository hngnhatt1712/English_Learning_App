package com.nhom21.english_learning_app.core.navigation

import androidx.compose.runtime.Composable
import androidx.navigation.NavBackStackEntry
import androidx.navigation.NavGraphBuilder
import androidx.navigation.compose.composable
import androidx.navigation.navigation

/** Slots keep graph registration independent of Hilt and screen state ownership. */
internal fun NavGraphBuilder.authGraph(
    startDestination: Any = Login,
    login: @Composable () -> Unit,
    signup: @Composable () -> Unit,
    selectLevel: @Composable () -> Unit,
    welcomeSuccess: @Composable () -> Unit,
    forgotPassword: @Composable () -> Unit
) {
    navigation<AuthGraph>(startDestination = startDestination) {
        composable<Login> { login() }
        composable<Signup> { signup() }
        composable<SelectLevel> { selectLevel() }
        composable<WelcomeSuccess> { welcomeSuccess() }
        composable<ForgotPassword> { forgotPassword() }
    }
}

internal fun NavGraphBuilder.mainGraph(
    startDestination: Any = Home,
    learnRound: @Composable (NavBackStackEntry) -> Unit = {},
    flashcardLibrary: @Composable () -> Unit = {},
    flashcardReview: @Composable () -> Unit = {},
    wordMemory: @Composable () -> Unit = {},
    memoryLab: @Composable () -> Unit = {},
    vocabularyQuizSetup: @Composable () -> Unit = {},
    grammarCatalog: @Composable () -> Unit = {},
    grammarLesson: @Composable (NavBackStackEntry) -> Unit = {},
    grammarPractice: @Composable (NavBackStackEntry) -> Unit = {},
    grammarQuiz: @Composable (NavBackStackEntry) -> Unit = {},
    statistics: @Composable () -> Unit = {},
    profileEdit: @Composable (NavBackStackEntry) -> Unit = {},
    profileChangePassword: @Composable (NavBackStackEntry) -> Unit = {},
    profileNotifications: @Composable () -> Unit = {},
    profileAppearance: @Composable () -> Unit = {},
    profileContact: @Composable () -> Unit = {},
    content: @Composable (MainTab, NavBackStackEntry) -> Unit
) {
    navigation<MainGraph>(startDestination = startDestination) {
        composable<Home> { content(MainTab.HOME, it) }
        composable<Statistics> { statistics() }
        composable<Lesson> { content(MainTab.LESSON, it) }
        composable<Practice> { content(MainTab.PRACTICE, it) }
        composable<Profile> { content(MainTab.PROFILE, it) }
        composable<ProfileEdit> { profileEdit(it) }
        composable<ProfileChangePassword> { profileChangePassword(it) }
        composable<ProfileNotifications> { profileNotifications() }
        composable<ProfileAppearance> { profileAppearance() }
        composable<ProfileContact> { profileContact() }
        composable<LearnRound> { learnRound(it) }
        composable<FlashcardLibrary> { flashcardLibrary() }
        composable<FlashcardReview> { flashcardReview() }
        composable<WordMemoryPage> { wordMemory() }
        composable<MemoryLabPage> { memoryLab() }
        composable<VocabularyQuizSetup> { vocabularyQuizSetup() }
        composable<GrammarCatalog> { grammarCatalog() }
        composable<GrammarLessonDetails> { grammarLesson(it) }
        composable<GrammarPracticeGame> { grammarPractice(it) }
        composable<GrammarQuizGame> { grammarQuiz(it) }
    }
}
