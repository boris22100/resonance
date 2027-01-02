package fr.resonance.android.data

import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import okhttp3.Request
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class HttpUtilsTest {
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
    fun responseToStringDoesNotIncludeBody() {
        server.enqueue(MockResponse(body = "private-body"))
        val request = Request.Builder().url(server.url("/")).build()
        val response = executeLimited(OkHttpClient(), request, 100)
        assertEquals(200, response.code)
        assertFalse(response.toString().contains("private-body"))
    }

    @Test
    fun enforcesLimitWhileReading() {
        server.enqueue(MockResponse(body = "12345678901"))
        val request = Request.Builder().url(server.url("/")).build()
        val error = try {
            executeLimited(OkHttpClient(), request, 10)
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertTrue(error is QobuzException)
        assertFalse(error.toString().contains("12345678901"))
    }
}
