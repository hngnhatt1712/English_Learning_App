package com.nhom21.english_learning_app.core.navigation

import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.hilt.lifecycle.viewmodel.compose.hiltViewModel
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.navigation.NavDestination.Companion.hasRoute
import androidx.navigation.NavDestination.Companion.hierarchy
import androidx.navigation.toRoute
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.nhom21.english_learning_app.features.lesson.LessonViewModel
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import com.nhom21.english_learning_app.core.network.SessionEvents
import com.nhom21.english_learning_app.features.auth.ForgotPasswordRoute
import com.nhom21.english_learning_app.features.auth.LoginRoute
import com.nhom21.english_learning_app.features.auth.SelectLevelRoute
import com.nhom21.english_learning_app.features.auth.SignupRoute
import com.nhom21.english_learning_app.features.auth.WelcomeSuccessScreen
import com.nhom21.english_learning_app.features.grammar.lesson.GrammarLessonContent
import com.nhom21.english_learning_app.features.grammar.lesson.GrammarLessonRoute
import com.nhom21.english_learning_app.features.grammar.lesson.GrammarLessonViewModel
import com.nhom21.english_learning_app.features.grammar.practice.GrammarPracticeRoute
import com.nhom21.english_learning_app.features.grammar.list.GrammarListContent
import com.nhom21.english_learning_app.features.grammar.list.GrammarListMode
import com.nhom21.english_learning_app.features.grammar.list.GrammarListRoute
import com.nhom21.english_learning_app.features.grammar.list.GrammarListViewModel
import com.nhom21.english_learning_app.features.grammar.quiz.GrammarQuizRoute
import com.nhom21.english_learning_app.features.home.HomeRoute
import com.nhom21.english_learning_app.features.home.HomeViewModel
import com.nhom21.english_learning_app.features.lesson.LessonRoute
import com.nhom21.english_learning_app.features.lesson.RoundKind
import com.nhom21.english_learning_app.features.practice.PracticeHubRoute
import com.nhom21.english_learning_app.features.practice.PracticeHubUiState
import com.nhom21.english_learning_app.features.vocabulary.VocabularyQuizRoute
import com.nhom21.english_learning_app.features.profile.ProfileViewModel
import com.nhom21.english_learning_app.features.profile.ProfileRoute
import com.nhom21.english_learning_app.features.flashcard.FlashcardLibraryRoute
import com.nhom21.english_learning_app.features.flashcard.FlashcardLibraryViewModel
import com.nhom21.english_learning_app.features.flashcard.FlashcardReviewRoute
import com.nhom21.english_learning_app.features.flashcard.FlashcardViewModel
import com.nhom21.english_learning_app.features.round.RoundRoute
import com.nhom21.english_learning_app.features.progress.ProgressRoute

/**
 * Root Navigation Host for the application (Sprint 3).
 *
 * Auth and Main are separate nested graphs on one NavController. Login remains the
 * start destination until the separate Splash/session-validation task is implemented.
 * No token-only shortcut bypasses the server-confirmed selected-level decision.
 */
@Composable
fun AppNavHost(
    navController: NavHostController = rememberNavController(),
    startDestination: Any = Login, // temporary until Splash exists
    modifier: Modifier = Modifier,
    sessionEvents: SessionEvents? = null
) {
    val lifecycleOwner = LocalLifecycleOwner.current

    if (sessionEvents != null) {
        LaunchedEffect(sessionEvents, navController, lifecycleOwner) {
            lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
                sessionEvents.sessionExpired.collect {
                    val isOnLogin = navController.currentBackStackEntry
                        ?.destination
                        ?.hasRoute<Login>() == true
                    navController.applyCommand(AppNavTransitions.onSessionExpired(isOnLogin))
                }
            }
        }
    }

    val currentEntry by navController.currentBackStackEntryAsState()
    val isInMain = currentEntry?.destination?.hierarchy?.any { it.hasRoute<MainGraph>() } == true
    // Share Home's existing review badge/state across all tabs, scoped to this login session.
    val mainEntry = if (isInMain) {
        remember(currentEntry) { navController.getBackStackEntry(MainGraph) }
    } else null
    val homeViewModel = mainEntry?.let { hiltViewModel<HomeViewModel>(it) }
    val homeState = homeViewModel?.uiState?.collectAsStateWithLifecycle()?.value
    if (homeViewModel != null && currentEntry?.destination.mainTab() != null) {
        LifecycleResumeEffect(homeViewModel) {
            homeViewModel.onMainResume()
            onPauseOrDispose { homeViewModel.onMainPause() }
        }
    }
    val startsInMain = startDestination == MainGraph ||
        MainTab.entries.any { it.destination == startDestination }

    MainScaffold(
        navController = navController,
        modifier = modifier,
        hasPracticeNotification = homeState?.let { PracticeHubUiState.from(it).hasDueWords } == true
    ) { contentPadding ->
        NavHost(
            navController = navController,
            startDestination = if (startsInMain) MainGraph else AuthGraph,
            modifier = Modifier.padding(contentPadding).consumeWindowInsets(contentPadding)
        ) {
            authGraph(
                startDestination = if (startsInMain || startDestination == AuthGraph) Login else startDestination,
                login = {
                    LoginRoute(
                        onLoginSuccess = { selectedLevelId ->
                            sessionEvents?.resetSession()
                            navController.applyCommand(AppNavTransitions.onLoginSuccess(selectedLevelId))
                        },
                        onRegisterClick = {
                            navController.applyCommand(AppNavTransitions.onLoginRegisterClick())
                        },
                        onForgotPasswordClick = {
                            navController.navigate(ForgotPassword) {
                                launchSingleTop = true
                            }
                        }
                    )
                },
                signup = {
                    SignupRoute(
                        onSignupSuccess = {
                            sessionEvents?.resetSession()
                            navController.applyCommand(AppNavTransitions.onSignupSuccess())
                        },
                        onNavigateToLogin = {
                            navController.applyCommand(AppNavTransitions.onSignupBackToLogin())
                        }
                    )
                },
                selectLevel = {
                    SelectLevelRoute(
                        onNavigateNext = { confirmedLevelId ->
                            // Keep the existing PUT /profile confirmation guard.
                            if (confirmedLevelId.isNotBlank()) {
                                navController.applyCommand(AppNavTransitions.onSelectLevelSuccess())
                            }
                        }
                    )
                },
                welcomeSuccess = {
                    WelcomeSuccessScreen(
                        onContinueToLogin = {
                            navController.applyCommand(AppNavTransitions.onWelcomeContinue())
                        }
                    )
                },
                forgotPassword = {
                    ForgotPasswordRoute(onNavigateToLogin = { navController.popBackStack() })
                }
            )
            mainGraph(
                startDestination = MainTab.entries.firstOrNull { it.destination == startDestination }
                    ?.destination ?: Home,
                statistics = {
                    ProgressRoute(
                        home = homeViewModel,
                        onBack = {
                            if (navController.currentDestination?.hasRoute<Statistics>() == true) {
                                navController.popBackStack()
                            }
                        },
                        onReview = { navController.navigate(FlashcardReview) { launchSingleTop = true } },
                    )
                },
                flashcardLibrary = {
                    homeViewModel?.let { shared ->
                        FlashcardLibraryRoute(hiltViewModel<FlashcardLibraryViewModel>(), shared,
                            onBack = { navController.popBackStack() },
                            onReview = { navController.navigate(FlashcardReview) { launchSingleTop = true } },
                            onLesson = {
                                navController.popBackStack(FlashcardLibrary, inclusive = true)
                                navController.selectMainTab(MainTab.LESSON)
                            })
                    }
                },
                flashcardReview = {
                    FlashcardReviewRoute(hiltViewModel<FlashcardViewModel>(),
                        onBack = { navController.popBackStack() },
                        onLesson = {
                            navController.popBackStack(FlashcardLibrary, inclusive = true)
                            navController.selectMainTab(MainTab.LESSON)
                        },
                        onChanged = { owner ->
                            homeViewModel?.invalidateFlashcards(owner)
                        })
                },
                vocabularyQuizSetup = {
                    VocabularyQuizRoute(
                        onBack = { navController.popBackStack() },
                        onLesson = {
                            navController.popBackStack(VocabularyQuizSetup, inclusive = true)
                            navController.selectMainTab(MainTab.LESSON)
                        },
                        onSubmitted = { owner ->
                            if (homeViewModel?.invalidateQuiz(owner) == true) {
                                // Store on MainGraph: Profile can be parked in a saved tab back stack.
                                mainEntry?.savedStateHandle?.set("quizProfileDirty", owner)
                            }
                        },
                    )
                },
                grammarCatalog = {
                    GrammarListRoute(
                        onBack = { navController.popBackStack() },
                        onOpenLesson = { lessonId ->
                            if (navController.currentDestination?.hasRoute<GrammarCatalog>() == true) {
                                navController.navigate(GrammarLessonDetails(lessonId)) { launchSingleTop = true }
                            }
                        },
                        onOpenQuiz = { lessonId ->
                            if (navController.currentDestination?.hasRoute<GrammarCatalog>() == true) {
                                navController.navigate(GrammarQuizGame(lessonId)) { launchSingleTop = true }
                            }
                        },
                    )
                },
                grammarLesson = { entry ->
                    val catalog = remember(entry) {
                        navController.previousBackStackEntry?.takeIf { it.destination.hasRoute<GrammarCatalog>() }
                    }
                    val catalogViewModel = catalog?.let { hiltViewModel<GrammarListViewModel>(it) }
                    val catalogState = catalogViewModel?.uiState?.collectAsStateWithLifecycle()?.value
                    GrammarLessonRoute(
                        onBack = { navController.popBackStack() },
                        levels = catalogState?.levels.orEmpty(),
                        onStartPractice = { lessonId ->
                            if (navController.currentDestination?.hasRoute<GrammarLessonDetails>() == true) {
                                navController.navigate(GrammarPracticeGame(lessonId)) { launchSingleTop = true }
                            }
                        },
                    )
                },
                grammarPractice = { entry ->
                    val lessonEntry = remember(entry) {
                        navController.previousBackStackEntry?.takeIf { it.destination.hasRoute<GrammarLessonDetails>() }
                    }
                    val lessonViewModel = lessonEntry?.let { hiltViewModel<GrammarLessonViewModel>(it) }
                    val lessonState = lessonViewModel?.uiState?.collectAsStateWithLifecycle()?.value
                    val lessonTitle = (lessonState?.content as? GrammarLessonContent.Ready)?.lesson?.title
                    GrammarPracticeRoute(
                        lessonTitle = lessonTitle,
                        onExit = { navController.popBackStack() },
                        onFinish = {
                            if (navController.currentDestination?.hasRoute<GrammarPracticeGame>() == true) {
                                if (!navController.popBackStack<GrammarCatalog>(inclusive = false)) {
                                    navController.popBackStack()
                                }
                            }
                        },
                    )
                },
                grammarQuiz = { entry ->
                    val lessonId = remember(entry) { entry.toRoute<GrammarQuizGame>().lessonId }
                    val catalog = remember(entry) {
                        navController.previousBackStackEntry?.takeIf { it.destination.hasRoute<GrammarCatalog>() }
                    }
                    val catalogViewModel = catalog?.let { hiltViewModel<GrammarListViewModel>(it) }
                    val catalogState = catalogViewModel?.uiState?.collectAsStateWithLifecycle()?.value
                    val lessons = (catalogState?.content as? GrammarListContent.Ready)?.lessons
                    GrammarQuizRoute(
                        lessonTitle = lessons?.firstOrNull { it.id == lessonId }?.title,
                        onExit = {
                            if (navController.currentDestination?.hasRoute<GrammarQuizGame>() == true) {
                                navController.popBackStack()
                            }
                        },
                        onSubmitted = { owner ->
                            catalogViewModel?.markQuizDirty(owner)
                            if (homeViewModel?.invalidateQuiz(owner) == true) {
                                mainEntry?.savedStateHandle?.set("quizProfileDirty", owner)
                            }
                        },
                    )
                },
                learnRound = { entry ->
                    val route = remember(entry) { entry.toRoute<LearnRound>() }
                    RoundRoute(
                        onExit = { navController.popBackStack() },
                        onSubmitted = {
                            navController.previousBackStackEntry?.savedStateHandle?.set("submittedRound", route.roundId)
                            homeViewModel?.markRoundProgressDirty()
                        },
                        onFlashcardsChanged = { homeViewModel?.markRoundProgressDirty() },
                        onProgressChanged = { progress ->
                            navController.previousBackStackEntry?.savedStateHandle?.let { handle ->
                                val previous = RoundProgressRefresh.decode(handle[RoundProgressRefresh.KEY])
                                handle[RoundProgressRefresh.KEY] = (previous?.merge(progress) ?: progress).encode()
                            }
                        },
                        onOpenLesson = { target ->
                            val lessonEntry = navController.getBackStackEntry(Lesson)
                            lessonEntry.savedStateHandle[LessonFocusTarget.KEY] = target.encode()
                            homeViewModel?.markRoundProgressDirty()
                            // Pop the completed Round instead of stacking another Lesson/Result route.
                            navController.popBackStack(Lesson, inclusive = false)
                        },
                        topicName = route.topicName,
                        isMatching = route.isMatching,
                        isApplication = route.isApplication,
                        isFinalReview = route.isFinalReview,
                        roundId = route.roundId,
                    )
                }
            ) { tab, entry ->
                when (tab) {
                    MainTab.HOME -> {
                        val parent = remember(entry) { navController.getBackStackEntry(MainGraph) }
                        HomeRoute(
                            viewModel = hiltViewModel(parent),
                            onNavigateToLesson = { navController.selectMainTab(MainTab.LESSON) },
                            onNavigateToPractice = { navController.selectMainTab(MainTab.PRACTICE) },
                            onNavigateToProgress = { navController.navigate(Statistics) { launchSingleTop = true } },
                            onNavigateToFlashcards = { navController.navigate(FlashcardLibrary) { launchSingleTop = true } },
                        )
                    }
                    MainTab.LESSON -> {
                        val lesson = hiltViewModel<LessonViewModel>(entry)
                        LifecycleResumeEffect(Unit, lifecycleOwner = entry) {
                            val refresh = RoundProgressRefresh.consume(entry.savedStateHandle)
                            val target = LessonFocusTarget.consume(entry.savedStateHandle)
                            if (target != null) lesson.openCompletionTarget(target, refresh)
                            else refresh?.let(lesson::refreshProgress)
                            onPauseOrDispose {}
                        }
                        LessonRoute(
                            viewModel = lesson,
                            onRoundStart = { roundId, topicName, kind ->
                                navController.navigate(
                                    LearnRound(
                                        roundId = roundId,
                                        topicName = topicName,
                                        isMatching = kind == RoundKind.MATCHING,
                                        isApplication = kind == RoundKind.APPLICATION,
                                        isFinalReview = kind == RoundKind.FINAL_REVIEW,
                                    )
                                ) {
                                    launchSingleTop = true
                                }
                            }
                        )
                    }
                    MainTab.PRACTICE -> {
                        val parent = remember(entry) { navController.getBackStackEntry(MainGraph) }
                        PracticeHubRoute(
                            viewModel = hiltViewModel(parent),
                            onFlashcards = { navController.navigate(FlashcardLibrary) { launchSingleTop = true } },
                            onVocabularyQuiz = { navController.navigate(VocabularyQuizSetup) { launchSingleTop = true } },
                            onGrammar = { navController.openGrammarCatalog(GrammarListMode.LESSON) },
                            onGrammarQuiz = { navController.openGrammarCatalog(GrammarListMode.QUIZ) },
                        )
                    }
                    MainTab.PROFILE -> {
                        val profile = hiltViewModel<ProfileViewModel>(entry)
                        LifecycleResumeEffect(Unit, lifecycleOwner = entry) {
                            if (mainEntry?.savedStateHandle?.remove<String>("quizProfileDirty") != null) profile.loadProfile()
                            onPauseOrDispose {}
                        }
                        ProfileRoute(viewModel = profile,
                            onLoggedOut = { navController.applyCommand(AppNavTransitions.onLogout()) })
                    }
                }
            }
        }
    }
}

private fun NavHostController.openGrammarCatalog(mode: GrammarListMode) {
    if (currentDestination?.hasRoute<Practice>() == true) {
        navigate(GrammarCatalog(mode)) { launchSingleTop = true }
    }
}
