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
import java.util.Base64

class TidalApiTest {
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
    fun validatesTokenWithSession() = runTest {
        server.enqueue(MockResponse(body = "{\"userId\":123,\"countryCode\":\"FR\"}"))
        api().connect(token)
        val request = server.takeRequest()
        assertEquals("/v1/sessions", request.url.encodedPath)
        assertEquals("Bearer ${token.value}", request.headers["Authorization"])
        assertFalse(request.target.contains(token.value))
    }

    @Test
    fun searchesWithSessionCountryAndMapsAvailableTracks() = runTest {
        server.enqueue(MockResponse(body = "{\"userId\":123,\"countryCode\":\"FR\"}"))
        server.enqueue(
            MockResponse(
                body = """
                    {"tracks":{"items":[
                        {"id":42,"title":"Chanson","version":"Live","duration":178,
                         "allowStreaming":true,"streamReady":true,
                         "artist":{"name":"Artiste"},"album":{"title":"Album"}},
                        {"id":43,"title":"Indisponible","allowStreaming":false,"streamReady":true}
                    ]}}
                """.trimIndent(),
            ),
        )
        val tracks = api().search("Artiste Titre", token)
        assertEquals(1, tracks.size)
        assertEquals("Chanson (Live)", tracks[0].title)
        assertEquals("Artiste", tracks[0].artist)
        assertEquals("Album", tracks[0].album)
        server.takeRequest()
        val request = server.takeRequest()
        assertEquals("/v1/search", request.url.encodedPath)
        assertEquals("FR", request.url.queryParameter("countryCode"))
        assertEquals("Artiste Titre", request.url.queryParameter("query"))
    }

    @Test
    fun getsLosslessStreamWithExpectedPlaybackParameters() = runTest {
        val manifest = Base64.getEncoder().encodeToString(
            """{"mimeType":"audio/flac","codecs":"flac","encryptionType":"NONE","urls":["https://audio-hls.tidal.com/file"]}""".toByteArray(),
        )
        server.enqueue(
            MockResponse(
                body = "{\"manifestMimeType\":\"application/vnd.tidal.bts\",\"manifest\":\"$manifest\",\"audioQuality\":\"LOSSLESS\"}",
            ),
        )
        val stream = api().stream(42, token, AudioQuality.LOSSLESS)
        assertEquals(AudioFormat("flac", "audio/flac"), stream.format)
        assertEquals("https://audio-hls.tidal.com/file", stream.url.value)
        val request = server.takeRequest()
        assertEquals("/v1/tracks/42/playbackinfopostpaywall", request.url.encodedPath)
        assertEquals("LOSSLESS", request.url.queryParameter("audioquality"))
        assertEquals("STREAM", request.url.queryParameter("playbackmode"))
        assertEquals("FULL", request.url.queryParameter("assetpresentation"))
    }

    @Test
    fun authenticationErrorDoesNotDiscloseTokenOrBody() = runTest {
        server.enqueue(MockResponse(code = 401, body = "private-body"))
        val error = try {
            api().connect(token)
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertTrue(error is MusicAuthException)
        assertFalse(error.toString().contains(token.value))
        assertFalse(error.toString().contains("private-body"))
    }

    @Test
    fun malformedPlaybackResponseIsSanitized() = runTest {
        server.enqueue(MockResponse(body = "private-body"))
        val error = try {
            api().stream(42, token, AudioQuality.LOSSLESS)
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertTrue(error is MusicConfigException)
        assertFalse(error.toString().contains("private-body"))
    }

    private fun api(): TidalApi = TidalApi(
        OkHttpClient.Builder().followRedirects(false).build(),
        server.url("/v1/"),
    )
}
