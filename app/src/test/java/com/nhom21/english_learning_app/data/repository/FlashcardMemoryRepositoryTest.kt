package com.nhom21.english_learning_app.data.repository

import androidx.lifecycle.viewModelScope
import com.nhom21.english_learning_app.FsrsFixtures
import com.nhom21.english_learning_app.MainDispatcherRule
import com.nhom21.english_learning_app.core.network.ApiErrorParser
import com.nhom21.english_learning_app.core.network.ApiErrorType
import com.nhom21.english_learning_app.core.network.ApiFailure
import com.nhom21.english_learning_app.core.network.ApiResult
import com.nhom21.english_learning_app.core.network.AuthInterceptor
import com.nhom21.english_learning_app.core.network.FieldError
import com.nhom21.english_learning_app.core.network.InMemoryPreferencesDataStore
import com.nhom21.english_learning_app.core.network.NetworkModule
import com.nhom21.english_learning_app.core.network.SessionEvents
import com.nhom21.english_learning_app.core.network.SessionSnapshot
import com.nhom21.english_learning_app.core.network.TokenManager
import com.nhom21.english_learning_app.core.network.TransportIssue
import com.nhom21.english_learning_app.domain.model.FlashcardRating
import com.nhom21.english_learning_app.domain.model.MemoryLevel
import com.nhom21.english_learning_app.domain.model.MemorySimulationInput
import com.nhom21.english_learning_app.domain.model.SimulatedReviewInput
import com.nhom21.english_learning_app.domain.usecase.GetWordMemoryUseCase
import com.nhom21.english_learning_app.domain.usecase.SimulateMemoryUseCase
import com.nhom21.english_learning_app.features.flashcard.FlashcardSessionViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import okhttp3.Call
import okhttp3.EventListener
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/** Runs the app's own OkHttp client, interceptors, Retrofit and Json against a local server. */
@OptIn(ExperimentalCoroutinesApi::class)
class FlashcardMemoryRepositoryTest {
    @get:Rule val main = MainDispatcherRule()

    private val server = MockWebServer()
    private val tokens = TokenManager(InMemoryPreferencesDataStore())
    private val sessionEvents = SessionEvents()
    private val cancelledCalls = AtomicInteger()
    private val ratingReadTimeoutMillis = AtomicInteger(10_000)
    private lateinit var client: OkHttpClient
    private lateinit var repository: FlashcardRepositoryImpl
    private lateinit var getMemory: GetWordMemoryUseCase
    private lateinit var simulate: SimulateMemoryUseCase

    /** The two new calls, for behaviour that must be the same in both. */
    private val calls: Map<String, suspend (SessionSnapshot) -> ApiResult<Any>> = mapOf(
        "memory" to { getMemory(it, WORD_ID) },
        "simulate" to { simulate(it, INPUT) },
    )
    private val successFixture = mapOf("memory" to "memory-reviewed", "simulate" to "simulate-steady")

    @Before
    fun setUp() {
        server.start()
        val parser = ApiErrorParser(FsrsFixtures.json)
        val local = server.url("/")
        client = NetworkModule.provideOkHttpClient(
            AuthInterceptor(tokens, sessionEvents, parser), HttpLoggingInterceptor(),
        ).newBuilder()
            .addInterceptor { chain ->
                val url = chain.request().url.newBuilder().scheme(local.scheme).host(local.host).port(local.port).build()
                val request = chain.request().newBuilder().url(url).build()
                val timed = if (request.method == "POST") {
                    chain.withReadTimeout(ratingReadTimeoutMillis.get(), TimeUnit.MILLISECONDS)
                } else chain
                timed.proceed(request)
            }
            .eventListener(object : EventListener() {
                override fun canceled(call: Call) { cancelledCalls.incrementAndGet() }
            })
            .readTimeout(10, TimeUnit.SECONDS)
            .build()
        val api = NetworkModule.provideVocabularyApi(NetworkModule.provideRetrofit(client, FsrsFixtures.json))
        repository = FlashcardRepositoryImpl(api, parser)
        getMemory = GetWordMemoryUseCase(repository)
        simulate = SimulateMemoryUseCase(repository)
    }

    @After
    fun tearDown() = server.shutdown()

    @Test
    fun memoryRequestAndSuccess() = runTest {
        val session = login("token-a")
        server.enqueue(fixture("memory-reviewed"))

        val memory = getMemory(session, WORD_ID).success()

        assertEquals("home", memory.word)
        assertEquals(MemoryLevel.FAIR, memory.memoryLevel)
        val request = takeRequest()
        assertEquals("GET", request.method)
        assertEquals("/api/v1/flashcards/$WORD_ID/memory", request.path)
        assertEquals("Bearer token-a", request.getHeader("Authorization"))
        assertEquals(0L, request.bodySize)
    }

    @Test
    fun simulationRequestAndSuccess() = runTest {
        val session = login("token-a")
        server.enqueue(fixture("simulate-forgetful"))
        val input = MemorySimulationInput(90, listOf(
            SimulatedReviewInput(0, FlashcardRating.AGAIN), SimulatedReviewInput(0, FlashcardRating.GOOD),
            SimulatedReviewInput(2, FlashcardRating.HARD), SimulatedReviewInput(2, FlashcardRating.EASY),
        ))

        assertEquals(6, simulate(session, input).success().fsrsReviews.size)

        val request = takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/flashcards/memory/simulate", request.path)
        assertEquals("Bearer token-a", request.getHeader("Authorization"))
        // Compared as text: 2.0 or a missing targetRetention would be rejected with 422.
        assertEquals(
            """{"targetRetention":0.9,"reviews":[{"day":0,"rating":"again"},{"day":0,"rating":"good"},""" +
                """{"day":2,"rating":"hard"},{"day":2,"rating":"easy"}]}""",
            request.body.readUtf8(),
        )
    }

    @Test
    fun simulationSendsExactRetentionForEachPercent() = runTest {
        val session = login("token-a")
        for ((percent, text) in mapOf(80 to "0.8", 85 to "0.85", 90 to "0.9", 95 to "0.95")) {
            server.enqueue(fixture("simulate-steady"))
            simulate(session, INPUT.copy(targetRetentionPercent = percent)).success()
            assertTrue(takeRequest().body.readUtf8().startsWith("""{"targetRetention":$text,"reviews":["""))
        }
    }

    @Test
    fun errorsKeepTheirTypeAndMetadata() = runTest {
        for ((name, call) in calls) {
            val session = login("token-a")
            server.enqueue(error(404, "not-found"))
            call(session).failure().let {
                assertEquals(name, ApiErrorType.NOT_FOUND, it.type)
                assertEquals(404, it.httpStatus)
                assertEquals("trace-1", it.traceId)
            }
            server.enqueue(error(422, "validation-error",
                """[{"field":"reviews.1.day","message":"Out of order","code":"INVALID_VALUE"}]"""))
            call(session).failure().let {
                assertEquals(name, ApiErrorType.VALIDATION_ERROR, it.type)
                assertEquals(listOf(FieldError("reviews.1.day", "Out of order", "INVALID_VALUE")), it.fieldErrors)
            }
            server.enqueue(error(500, "internal-error"))
            assertEquals(name, ApiErrorType.INTERNAL_ERROR, call(session).failure().type)

            // An error envelope sent with HTTP 200 is still an error.
            server.enqueue(error(200, "not-found"))
            assertEquals(name, ApiErrorType.NOT_FOUND, call(session).failure().type)
            assertFalse(sessionEvents.isSessionExpired)
        }
    }

    @Test
    fun invalidBodiesAreInvalidResponses() = runTest {
        for ((name, call) in calls) {
            val session = login("token-a")
            for (body in listOf("{\"status\":true,", "<html></html>", ok("{}"), ok("null"))) {
                server.enqueue(MockResponse().setBody(body))
                val failure = call(session).failure()
                assertEquals("$name $body", ApiErrorType.UNKNOWN, failure.type)
                assertEquals("$name $body", TransportIssue.INVALID_RESPONSE, failure.transportIssue)
            }
        }
    }

    @Test
    fun lostConnectionIsNetworkError() = runTest {
        val session = login("token-a")
        server.shutdown()
        for ((name, call) in calls) {
            val failure = call(session).failure()
            assertEquals(name, ApiErrorType.NETWORK, failure.type)
            assertEquals(name, TransportIssue.PRE_CONNECTION, failure.transportIssue)
        }
    }

    @Test
    fun unauthorizedClearsTheSessionThroughTheSharedInterceptor() = runTest {
        for ((name, call) in calls) {
            sessionEvents.resetSession()
            val session = login("token-a")
            server.enqueue(error(401, "unauthorized"))
            assertEquals(name, ApiErrorType.UNAUTHORIZED, call(session).failure().type)
            assertNull(name, tokens.snapshot().session)
            assertTrue(name, sessionEvents.isSessionExpired)
        }
    }

    @Test
    fun cancellationIsRethrownAndCancelsTheHttpCall() = runTest {
        for ((name, call) in calls) {
            val session = login("token-a")
            server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
            val before = cancelledCalls.get()
            // Records what the call itself produced; the job is cancelled either way.
            val outcome = CompletableDeferred<Any>()
            val job = launch {
                try {
                    outcome.complete(call(session))
                } catch (e: CancellationException) {
                    outcome.complete(e)
                    throw e
                }
            }
            runCurrent()
            takeRequest()

            job.cancel()
            job.join()

            assertTrue("$name produced ${outcome.await()}", outcome.await() is CancellationException)
            assertEquals(name, before + 1, cancelledCalls.get())
        }
    }

    @Test
    fun requestOfAReplacedSessionIsNeverSent() = runTest {
        for ((name, call) in calls) {
            val old = login("token-a")
            login("token-b")
            assertEquals(name, ApiErrorType.NETWORK, call(old).failure().type)
        }
        assertEquals(0, server.requestCount)
    }

    /**
     * The repository returns whatever arrives. Dropping a late result is the job of
     * [FlashcardSessionViewModel.current], which every flashcard ViewModel uses, so it is tested with that class.
     */
    @Test
    fun resultArrivingAfterAccountSwitchIsDropped() = runTest(main.dispatcher) {
        for ((name, call) in calls) for (switchAccount in listOf(false, true)) {
            login("token-a")
            val release = holdResponse(fixture(successFixture.getValue(name)))
            val screen = Screen(tokens, call)
            advanceUntilIdle()
            screen.load()
            runCurrent()
            takeRequest()

            if (switchAccount) login("token-b")
            release.countDown()
            val arrived = screen.arrived.await()
            advanceUntilIdle()

            assertTrue(name, arrived is ApiResult.Success)
            assertEquals("$name switch=$switchAccount", if (switchAccount) null else arrived, screen.shown)
        }
    }

    @Test
    fun lateUnauthorizedOfTheOldAccountKeepsTheNewSession() = runTest {
        for ((name, call) in calls) {
            val old = login("token-a")
            val release = holdResponse(error(401, "unauthorized"))
            val done = CompletableDeferred<ApiResult<Any>>()
            launch { done.complete(call(old)) }
            runCurrent()
            takeRequest()
            login("token-b")
            release.countDown()

            assertEquals(name, ApiErrorType.UNAUTHORIZED, done.await().failure().type)
            assertEquals(name, "token-b", tokens.snapshot().session?.accessToken)
            assertFalse(name, sessionEvents.isSessionExpired)
        }
    }

    @Test
    fun postsAreSentOnceOnConnectionLossAndServerErrors() = runTest {
        val posts: Map<String, suspend (SessionSnapshot) -> ApiResult<Any>> = mapOf(
            "rate" to { repository.rate(it, WORD_ID, FlashcardRating.GOOD) },
            "simulate" to { simulate(it, INPUT) },
        )
        // OkHttp repeats a POST by itself on a stale pooled connection, on 408, and on 503 with Retry-After: 0.
        val answers = mapOf(
            "disconnect" to MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST),
            "408" to MockResponse().setResponseCode(408),
            "500" to error(500, "internal-error"),
            "503" to error(503, "internal-error").setHeader("Retry-After", "0"),
        )
        for ((name, post) in posts) for ((case, answer) in answers) {
            val session = login("token-a")
            server.enqueue(fixture("memory-reviewed"))
            getMemory(session, WORD_ID).success() // Leaves a pooled connection behind.
            takeRequest()
            val before = server.requestCount
            server.enqueue(answer)

            val failure = post(session).failure()

            if (case == "disconnect") assertEquals(name, ApiErrorType.NETWORK, failure.type)
            assertEquals("$name $case", "POST", takeRequest().method)
            assertNull("$name $case was sent again", server.takeRequest(200, TimeUnit.MILLISECONDS))
            assertEquals("$name $case", before + 1, server.requestCount)
        }
    }

    @Test
    fun ratingAfterServerClosesTheIdleConnectionUsesANewConnection() = runTest {
        val session = login("token-a")
        server.enqueue(fixture("memory-reviewed").setSocketPolicy(SocketPolicy.DISCONNECT_AT_END))
        getMemory(session, WORD_ID).success()
        assertEquals(0, takeRequest().sequenceNumber)
        // The pool measures real time. A fresh connection is required for this one-shot POST.
        Thread.sleep(4_000)
        assertEquals(0, client.connectionPool.idleConnectionCount())
        server.enqueue(error(500, "internal-error"))

        assertEquals(500, repository.rate(session, WORD_ID, FlashcardRating.GOOD).failure().httpStatus)

        val rating = takeRequest()
        assertEquals("POST", rating.method)
        assertEquals(0, rating.sequenceNumber)
        assertEquals(2, server.requestCount)
    }

    @Test
    fun ratingTimesOutWithoutResendingAndCanBeFollowedByAMemoryRead() = runTest {
        val session = login("token-a")
        ratingReadTimeoutMillis.set(250)
        server.enqueue(MockResponse().setHeadersDelay(1, TimeUnit.SECONDS).setBody("{}"))
        server.enqueue(fixture("memory-reviewed"))

        assertEquals(TransportIssue.TIMEOUT, repository.rate(session, WORD_ID, FlashcardRating.HARD).failure().transportIssue)
        assertEquals(WORD_ID, getMemory(session, WORD_ID).success().vocabularyId)

        assertEquals("POST", takeRequest().method)
        assertEquals("GET", takeRequest().method)
        assertEquals(2, server.requestCount)
    }

    private class Screen(
        tokens: TokenManager,
        private val call: suspend (SessionSnapshot) -> ApiResult<Any>,
    ) : FlashcardSessionViewModel(tokens) {
        val arrived = CompletableDeferred<ApiResult<Any>>()
        var shown: ApiResult<Any>? = null

        init { observeSession(reset = {}, load = {}) }

        fun load() {
            val owner = requireNotNull(session)
            val epoch = generation
            viewModelScope.launch {
                val result = call(owner)
                arrived.complete(result)
                if (current(owner, epoch)) shown = result
            }
        }
    }

    private suspend fun login(token: String): SessionSnapshot {
        tokens.saveToken(token)
        return requireNotNull(tokens.snapshot().session)
    }

    /** Answers only after the returned latch is released. */
    private fun holdResponse(response: MockResponse): CountDownLatch {
        val release = CountDownLatch(1)
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                release.await(5, TimeUnit.SECONDS)
                return response
            }
        }
        return release
    }

    private fun takeRequest(): RecordedRequest =
        server.takeRequest(5, TimeUnit.SECONDS).also { assertNotNull("No request arrived", it) }!!

    private fun fixture(name: String) = MockResponse().setBody(FsrsFixtures.read(name))

    private fun ok(data: String) = """{"status":true,"message":"OK","data":$data,"error":null}"""

    private fun error(code: Int, type: String, errors: String = "null") = MockResponse().setResponseCode(code).setBody(
        """{"status":false,"message":"Failed","data":null,"error":{"type":"$type","detail":"Detail","traceId":"trace-1","errors":$errors}}""")

    private fun <T> ApiResult<T>.success(): T = when (this) {
        is ApiResult.Success -> data
        is ApiResult.Failure -> error("Expected success, got $error")
    }

    private fun ApiResult<*>.failure(): ApiFailure = (this as? ApiResult.Failure)?.error ?: error("Expected failure, got $this")

    private companion object {
        const val WORD_ID = "00000000-0000-4000-8000-000000000006"
        val INPUT = MemorySimulationInput(90, listOf(SimulatedReviewInput(0, FlashcardRating.GOOD)))
    }
}
