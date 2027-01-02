package fr.resonance.android.data

import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.Headers.Companion.headersOf
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.Base64

class QobuzConfigLoaderTest {
    private lateinit var server: MockWebServer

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
    fun loadsLoginThenBundle() = runTest {
        server.enqueue(MockResponse(body = loginHtml))
        server.enqueue(MockResponse(body = syntheticBundle()))
        val config = loader().load()
        assertEquals("123456789", config.appId)
        assertEquals(listOf("B".repeat(32), "A".repeat(32)), config.secrets)
        assertEquals("/login", server.takeRequest().url.encodedPath)
        assertEquals("/resources/1.2.3-a123/bundle.js", server.takeRequest().url.encodedPath)
    }

    @Test
    fun rejectsCrossHostRedirectBeforeFollowingIt() = runTest {
        server.enqueue(
            MockResponse(
                code = 302,
                headers = headersOf("Location", "http://evil.example/login"),
            ),
        )
        val error = try {
            loader().load()
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertTrue(error is QobuzConfigException)
        assertEquals(1, server.requestCount)
    }

    private fun loader(): QobuzConfigLoader = QobuzConfigLoader(
        OkHttpClient.Builder().followRedirects(false).build(),
        server.url("/"),
    )

    private val loginHtml = "<script src=\"/resources/1.2.3-a123/bundle.js\"></script>"

    private fun syntheticBundle(): String = buildString {
        append(segment('A', "paris", "Paris"))
        append(segment('B', "london", "London"))
        append("production:{api:{appId:\"123456789\",appSecret:\"")
        append("x".repeat(32))
        append("\"}}")
    }

    private fun segment(secretChar: Char, timezone: String, displayTimezone: String): String {
        val secret = secretChar.toString().repeat(32)
        val encoded = Base64.getEncoder().encodeToString(secret.toByteArray()) + "X".repeat(44)
        val seed = encoded.substring(0, 20)
        val info = encoded.substring(20, 40)
        val extras = encoded.substring(40)
        return "a.initialSeed(\"$seed\",window.utimezone.$timezone)\n" +
            "name:\"Player/$displayTimezone\",info:\"$info\",extras:\"$extras\"\n"
    }
}
