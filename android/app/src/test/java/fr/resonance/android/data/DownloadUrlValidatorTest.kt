package fr.resonance.android.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class DownloadUrlValidatorTest {
    private val validator = QobuzDownloadUrlValidator()

    @Test
    fun acceptsHttpsQobuzHosts() {
        assertEquals("stream.qobuz.com", validator.validate("https://stream.qobuz.com/file").host)
        assertEquals("qobuz.com", validator.validate("https://qobuz.com/file").host)
        assertEquals("cdn.qobuz.io", validator.validate("https://cdn.qobuz.io/file").host)
    }

    @Test
    fun rejectsUnsafeUrls() {
        listOf(
            "http://stream.qobuz.com/file",
            "https://qobuz.com.evil.example/file",
            "https://evil.example/file",
            "https://user:pass@stream.qobuz.com/file",
            "https://stream.qobuz.com:444/file",
        ).forEach { url ->
            assertThrows(DownloadException::class.java) { validator.validate(url) }
        }
    }
}
