package fr.resonance.android.data

import kotlinx.coroutines.test.runTest
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.Headers.Companion.headersOf
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.OutputStream

class DownloadRepositoryTest {
    private lateinit var server: MockWebServer
    private val track = Track(42, "Titre", "Artiste", "Album", 178)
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
    fun downloadsBytesAndReportsProgress() = runTest {
        val content = byteArrayOf(1, 2, 3, 4, 5)
        server.enqueue(binaryResponse(content))
        val output = MemoryOutput()
        val progress = mutableListOf<DownloadProgress>()
        val downloaded = repository(server.url("/file").toString()).download(
            track,
            token,
            AudioQuality.LOSSLESS,
            output,
        ) { progress.add(it) }
        assertEquals(content.size.toLong(), downloaded)
        assertArrayEquals(content, output.bytes.toByteArray())
        assertEquals("audio/flac", output.mimeType)
        assertEquals("flac", output.extension)
        assertEquals(content.size.toLong(), progress.last().bytes)
        assertEquals(content.size.toLong(), progress.last().totalBytes)
        assertNull(server.takeRequest().headers["Authorization"])
    }

    @Test
    fun followsValidatedRedirect() = runTest {
        server.enqueue(MockResponse(code = 302, headers = headersOf("Location", "/final")))
        server.enqueue(binaryResponse(byteArrayOf(7, 8, 9)))
        val output = MemoryOutput()
        repository(server.url("/start").toString()).download(
            track,
            token,
            AudioQuality.LOSSLESS,
            output,
        ) {}
        assertEquals(2, server.requestCount)
        assertEquals("/start", server.takeRequest().url.encodedPath)
        assertEquals("/final", server.takeRequest().url.encodedPath)
        assertArrayEquals(byteArrayOf(7, 8, 9), output.bytes.toByteArray())
    }

    @Test
    fun rejectsRedirectBeforeRequestingTarget() = runTest {
        server.enqueue(MockResponse(code = 302, headers = headersOf("Location", "/evil")))
        val validator = DownloadUrlValidator { raw ->
            val url = raw.toHttpUrl()
            if (url.encodedPath == "/evil") throw DownloadException("URL refusée")
            url
        }
        val repository = repository(server.url("/start").toString(), validator)
        val error = try {
            repository.download(track, token, AudioQuality.LOSSLESS, MemoryOutput()) {}
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertTrue(error is DownloadException)
        assertEquals(1, server.requestCount)
    }

    @Test
    fun httpErrorDoesNotDiscloseSignedUrlOrBody() = runTest {
        server.enqueue(MockResponse(code = 500, body = "private-body"))
        val repository = repository(server.url("/file?signature=sensitive").toString())
        val error = try {
            repository.download(track, token, AudioQuality.LOSSLESS, MemoryOutput()) {}
            null
        } catch (error: Exception) {
            error
        }
        assertNotNull(error)
        assertFalse(error.toString().contains("sensitive"))
        assertFalse(error.toString().contains("private-body"))
    }

    private fun repository(
        url: String,
        validator: DownloadUrlValidator = DownloadUrlValidator { it.toHttpUrl() },
    ): DownloadRepository {
        val provider = object : StreamProvider {
            override suspend fun stream(
                trackId: Long,
                token: UserToken,
                quality: AudioQuality,
            ): AudioStream = AudioStream(
                SignedDownloadUrl(url),
                AudioFormat("flac", "audio/flac"),
            )
        }
        return DownloadRepository(
            OkHttpClient.Builder().followRedirects(false).build(),
            provider,
            validator,
        )
    }

    private fun binaryResponse(content: ByteArray): MockResponse =
        MockResponse.Builder()
            .code(200)
            .body(Buffer().write(content))
            .build()

    private class MemoryOutput : DownloadOutput {
        val bytes = ByteArrayOutputStream()
        var mimeType: String? = null
        var extension: String? = null

        override suspend fun write(
            track: Track,
            mimeType: String,
            extension: String,
            block: suspend (OutputStream) -> Long,
        ): Long {
            this.mimeType = mimeType
            this.extension = extension
            return block(bytes)
        }
    }
}
