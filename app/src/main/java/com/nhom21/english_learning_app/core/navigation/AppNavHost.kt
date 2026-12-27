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
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.core.notifications.NotificationLinks
import com.nhom21.english_learning_app.core.notifications.NotificationTarget
import java.io.IOException
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.onSubscription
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
import com.nhom21.english_learning_app.features.profile.ChangePasswordScreen
import com.nhom21.english_learning_app.features.profile.EditProfileScreen
import com.nhom21.english_learning_app.features.profile.ProfileRoute
import com.nhom21.english_learning_app.features.profile.AppearanceSettingsScreen
import com.nhom21.english_learning_app.features.profile.NotificationSettingsScreen
import com.nhom21.english_learning_app.features.profile.ContactUsScreen
import com.nhom21.english_learning_app.features.flashcard.FlashcardLibraryRoute
import com.nhom21.english_learning_app.features.flashcard.FlashcardLibraryViewModel
import com.nhom21.english_learning_app.features.flashcard.FlashcardReviewRoute
import com.nhom21.english_learning_app.features.flashcard.FlashcardViewModel
import com.nhom21.english_learning_app.features.flashcard.MemoryLabRoute
import com.nhom21.english_learning_app.features.flashcard.WordMemoryRoute
import com.nhom21.english_learning_app.features.flashcard.WordMemoryViewModel
import com.nhom21.english_learning_app.features.round.RoundRoute
import com.nhom21.english_learning_app.features.progress.ProgressRoute

/**
 * Root Navigation Host for the application (Sprint 3).
 *
 * Splash confirms the initial destination. Auth and Main then share one NavController.
 */
@Composable
fun AppNavHost(
    navController: NavHostController = rememberNavController(),
    startDestination: Any = Login,
    modifier: Modifier = Modifier,
    sessionEvents: SessionEvents? = null,
    notificationLinks: NotificationLinks? = null,
    tokens: TokenManager? = null
) {
    val lifecycleOwner = LocalLifecycleOwner.current

    if (sessionEvents != null) {
        LaunchedEffect(sessionEvents, navController, lifecycleOwner) {
            lifecycleOwner.repeatOnLifecycle(Lifecycle.State.STARTED) {
                sessionEvents.sessionExpired.onSubscription {
                    if (sessionEvents.isSessionExpired) emit(Unit)
                }.collect {
                    notificationLinks?.clear()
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
    if (notificationLinks != null && tokens != null) {
        val link by notificationLinks.pending.collectAsStateWithLifecycle()
        val pending = link
        val destinationEntry = currentEntry
        LaunchedEffect(pending, destinationEntry) {
            if (pending == null || destinationEntry == null) return@LaunchedEffect
            // A cold-start graph can emit Home before NavHost has completed the initial transition.
            destinationEntry.lifecycle.currentStateFlow.first { it == Lifecycle.State.RESUMED }
            if (navController.currentBackStackEntry != destinationEntry) return@LaunchedEffect
            if (isInMain) {
                try {
                    tokens.withCurrentSession { session ->
                        if (pending.belongsTo(session.generation) &&
                            navController.currentDestination?.hierarchy?.any { it.hasRoute<MainGraph>() } == true &&
                            notificationLinks.consume(pending)
                        ) navController.openNotificationTarget(pending.target)
                    }
                } catch (_: IOException) {
                    // The request cannot be attributed to an authenticated session.
                }
            }
            notificationLinks.consume(pending)
        }
    }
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
                            notificationLinks?.clear()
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
                            notificationLinks?.clear()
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
                profileEdit = { entry ->
                    val parent = remember(entry) { navController.getBackStackEntry(MainGraph) }
                    EditProfileScreen(
                        viewModel = hiltViewModel(parent),
                        onBack = {
                            if (navController.currentBackStackEntry == entry) navController.popBackStack()
                        },
                        onSaved = {
                            if (navController.currentBackStackEntry == entry) {
                                homeViewModel?.markRoundProgressDirty()
                                navController.popBackStack()
                            }
                        },
                    )
                },
                profileChangePassword = { entry ->
                    val parent = remember(entry) { navController.getBackStackEntry(MainGraph) }
                    ChangePasswordScreen(viewModel = hiltViewModel(parent)) {
                        if (navController.currentBackStackEntry == entry) navController.popBackStack()
                    }
                },
                profileNotifications = { NotificationSettingsScreen(onBack = { navController.popBackStack() }) },
                profileAppearance = { AppearanceSettingsScreen(onBack = { navController.popBackStack() }) },
                profileContact = { ContactUsScreen(onBack = { navController.popBackStack() }) },
                statistics = {
                    ProgressRoute(
                        home = homeViewModel,
                        onBack = {
                            if (navController.currentDestination?.hasRoute<Statistics>() == true) {
                                navController.popBackStack()
                            }
                        },
                        onReview = { navController.navigate(FlashcardReview) { launchSingleTop = true } },
                        onMemoryLab = {
                            if (navController.currentDestination?.hasRoute<Statistics>() == true) {
                                navController.navigate(MemoryLabPage) { launchSingleTop = true }
                            }
                        },
                    )
                },
                memoryLab = {
                    MemoryLabRoute(onBack = {
                        if (navController.currentDestination?.hasRoute<MemoryLabPage>() == true) {
                            navController.popBackStack()
                        }
                    })
                },
                flashcardLibrary = {
                    homeViewModel?.let { shared ->
                        FlashcardLibraryRoute(hiltViewModel<FlashcardLibraryViewModel>(), shared,
                            onBack = { navController.popBackStack() },
                            onReview = { navController.navigate(FlashcardReview) { launchSingleTop = true } },
                            onLesson = {
                                navController.popBackStack(FlashcardLibrary, inclusive = true)
                                navController.selectMainTab(MainTab.LESSON)
                            },
                            onWordClick = { navController.openWordMemory(it.id) })
                    }
                },
                flashcardReview = {
                    val library = remember {
                        navController.previousBackStackEntry?.takeIf { it.destination.hasRoute<FlashcardLibrary>() }
                    }
                    val libraryViewModel = library?.let { hiltViewModel<FlashcardLibraryViewModel>(it) }
                    FlashcardReviewRoute(hiltViewModel<FlashcardViewModel>(),
                        onBack = { navController.popBackStack() },
                        onLesson = {
                            navController.popBackStack(FlashcardLibrary, inclusive = true)
                            navController.selectMainTab(MainTab.LESSON)
                        },
                        onChanged = { owner, confirmed ->
                            libraryViewModel?.markReviewed(owner)
                            if (homeViewModel?.invalidateFlashcards(owner) == true && confirmed) {
                                mainEntry?.savedStateHandle?.set(PROFILE_DIRTY_OWNER, owner)
                            }
                        })
                },
                wordMemory = {
                    val library = remember {
                        navController.previousBackStackEntry?.takeIf { it.destination.hasRoute<FlashcardLibrary>() }
                    }
                    val libraryViewModel = library?.let { hiltViewModel<FlashcardLibraryViewModel>(it) }
                    WordMemoryRoute(hiltViewModel<WordMemoryViewModel>(), onBack = navController::closeWordMemory,
                        onWordGone = { owner -> libraryViewModel?.markWordGone(owner) })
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
                                mainEntry?.savedStateHandle?.set(PROFILE_DIRTY_OWNER, owner)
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
                                mainEntry?.savedStateHandle?.set(PROFILE_DIRTY_OWNER, owner)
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
                            homeViewModel?.let { home ->
                                home.markRoundProgressDirty()
                                home.uiState.value.ownerGeneration?.let { owner ->
                                    mainEntry?.savedStateHandle?.set(PROFILE_DIRTY_OWNER, owner)
                                }
                            }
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
                            onNavigateToLesson = { target ->
                                if (navController.currentDestination?.hasRoute<Home>() == true) {
                                    parent.savedStateHandle[LessonFocusTarget.KEY] = target?.let {
                                        LessonFocusTarget(it.levelId, it.topicId).encode()
                                    }
                                    navController.selectMainTab(MainTab.LESSON)
                                }
                            },
                            onNavigateToFlashcards = { navController.openFromHome(FlashcardLibrary) },
                            onNavigateToReview = { navController.openFromHome(FlashcardReview) },
                        )
                    }
                    MainTab.LESSON -> {
                        val lesson = hiltViewModel<LessonViewModel>(entry)
                        val parent = remember(entry) { navController.getBackStackEntry(MainGraph) }
                        LifecycleResumeEffect(Unit, lifecycleOwner = entry) {
                            val refresh = RoundProgressRefresh.consume(entry.savedStateHandle)
                            val target = LessonFocusTarget.consume(parent.savedStateHandle)
                                ?: LessonFocusTarget.consume(entry.savedStateHandle)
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
                        val parent = remember(entry) { navController.getBackStackEntry(MainGraph) }
                        val profile = hiltViewModel<ProfileViewModel>(parent)
                        LifecycleResumeEffect(Unit, lifecycleOwner = entry) {
                            val handle = parent.savedStateHandle
                            val owner = handle.remove<String>(PROFILE_DIRTY_OWNER)
                            profile.onResume(
                                isDirty = owner != null && owner == homeViewModel?.uiState?.value?.ownerGeneration,
                            )
                            onPauseOrDispose {}
                        }
                        ProfileRoute(
                            viewModel = profile,
                            onOpenDestination = { destination ->
                                if (navController.currentBackStackEntry == entry) {
                                    navController.navigate(destination) { launchSingleTop = true }
                                }
                            },
                            onLoggedOut = {
                                val isCurrentSession = navController.currentDestination?.hierarchy
                                    ?.any { it.hasRoute<MainGraph>() } == true &&
                                    navController.getBackStackEntry(MainGraph) == parent
                                if (isCurrentSession) navController.applyCommand(AppNavTransitions.onLogout())
                            },
                        )
                    }
                }
            }
        }
    }
}

internal const val PROFILE_DIRTY_OWNER = "learningProfileDirtyOwner"

private fun NavHostController.openNotificationTarget(target: NotificationTarget) {
    if (target == NotificationTarget.REVIEW &&
        currentDestination?.hasRoute<FlashcardReview>() == true &&
        previousBackStackEntry?.destination?.hasRoute<Home>() == true
    ) return
    if (currentDestination?.hasRoute<Home>() != true && !popBackStack(Home, inclusive = false)) {
        navigate(Home) {
            popUpTo<MainGraph>()
            launchSingleTop = true
        }
    }
    if (target == NotificationTarget.REVIEW) openFromHome(FlashcardReview)
}

private fun NavHostController.openFromHome(destination: Any) {
    if (currentDestination?.hasRoute<Home>() == true) {
        navigate(destination) { launchSingleTop = true }
    }
}

/** A second tap, on this word or another one, arrives before the library has left the screen. */
internal fun NavHostController.openWordMemory(vocabularyId: String) {
    if (currentDestination?.hasRoute<FlashcardLibrary>() == true) navigate(WordMemoryPage(vocabularyId)) { launchSingleTop = true }
}

/** A second tap on Back must not leave the library too. */
internal fun NavHostController.closeWordMemory() {
    if (currentDestination?.hasRoute<WordMemoryPage>() == true) popBackStack()
}

private fun NavHostController.openGrammarCatalog(mode: GrammarListMode) {
    if (currentDestination?.hasRoute<Practice>() == true) {
        navigate(GrammarCatalog(mode)) { launchSingleTop = true }
    }
}
