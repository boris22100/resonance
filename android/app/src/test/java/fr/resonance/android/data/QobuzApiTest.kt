package fr.resonance.android.data

import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class QobuzApiTest {
    private lateinit var server: MockWebServer
    private val token = UserToken("t".repeat(61))

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.close()
    }

    @Test
    fun searchesAndMapsAvailableTracks() = runTest {
        server.enqueue(
            MockResponse(
                body = """
                    {"tracks":{"items":[
                        {"id":42,"title":"Chanson","version":"Live","duration":178,
                         "performer":{"name":"Artiste"},"album":{"title":"Album"}},
                        {"id":43,"title":"Indisponible","streamable":false}
                    ]}}
                """.trimIndent(),
            ),
        )
        val tracks = api().search("Artiste Titre", token)
        assertEquals(1, tracks.size)
        assertEquals("Chanson (Live)", tracks[0].title)
        assertEquals("Artiste", tracks[0].artist)
        assertEquals("Album", tracks[0].album)
        assertEquals(178, tracks[0].durationSeconds)
        val request = server.takeRequest()
        assertEquals("Artiste Titre", request.url.queryParameter("query"))
        assertEquals("20", request.url.queryParameter("limit"))
        assertEquals("123456789", request.headers["X-App-Id"])
        assertEquals(token.value, request.headers["X-User-Auth-Token"])
        assertFalse(request.target.contains(token.value))
    }

    @Test
    fun validatesTokenWithUserProfile() = runTest {
        server.enqueue(MockResponse(body = "{\"id\":123}"))
        api().connect(token)
        val request = server.takeRequest()
        assertEquals("/api.json/0.2/user/get", request.url.encodedPath)
        assertEquals("123456789", request.url.queryParameter("app_id"))
    }

    @Test
    fun authenticationErrorDoesNotDiscloseTokenOrResponseBody() = runTest {
        server.enqueue(MockResponse(code = 401, body = "{\"error\":\"private-body\"}"))
        val error = try {
            api().connect(token)
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertTrue(error is QobuzAuthException)
        assertFalse(error.toString().contains(token.value))
        assertFalse(error.toString().contains("private-body"))
    }

    @Test
    fun directUrlTriesNextEphemeralSecretAfterBadRequest() = runTest {
        server.enqueue(MockResponse(code = 400, body = "{\"error\":\"private-body\"}"))
        server.enqueue(MockResponse(body = "{\"url\":\"https://stream.qobuz.com/signed-file\"}"))
        val api = api(secrets = listOf("first-secret", "second-secret"))
        val signed = api.directDownloadUrl(42, token)
        assertEquals("https://stream.qobuz.com/signed-file", signed.value)
        assertFalse(signed.toString().contains("signed-file"))
        assertEquals(2, server.requestCount)
        val first = server.takeRequest()
        val second = server.takeRequest()
        assertEquals("5", first.url.queryParameter("format_id"))
        assertEquals("stream", first.url.queryParameter("intent"))
        assertEquals("1700000000", first.url.queryParameter("request_ts"))
        assertFalse(first.url.queryParameter("request_sig") == second.url.queryParameter("request_sig"))
        assertFalse(first.target.contains("first-secret"))
        assertFalse(second.target.contains("second-secret"))
    }

    @Test
    fun rejectsConfigurationWithoutDisclosingCandidates() = runTest {
        repeat(2) {
            server.enqueue(MockResponse(code = 400, body = "{\"error\":\"private-body\"}"))
        }
        val api = api(secrets = listOf("first-secret", "second-secret"))
        val error = try {
            api.directDownloadUrl(42, token)
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertTrue(error is QobuzConfigurationRejectedException)
        assertFalse(error.toString().contains("first-secret"))
        assertFalse(error.toString().contains("second-secret"))
        assertFalse(error.toString().contains("private-body"))
    }

    private fun api(secrets: List<String> = listOf("test-secret")): QobuzApi {
        val config = QobuzConfig("123456789", secrets)
        val source = object : QobuzConfigSource {
            override suspend fun load(): QobuzConfig = config
        }
        return QobuzApi(
            client = OkHttpClient.Builder().followRedirects(false).build(),
            configProvider = QobuzConfigProvider(source),
            apiRoot = server.url("/api.json/0.2/"),
            clock = { 1_700_000_000 },
        )
    }
}
