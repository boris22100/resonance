package fr.resonance.android.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class DownloadUrlValidatorTest {
    private val validator = TidalDownloadUrlValidator()

    @Test
    fun acceptsHttpsTidalHosts() {
        assertEquals("audio-hls.tidal.com", validator.validate("https://audio-hls.tidal.com/file").host)
        assertEquals("tidal.com", validator.validate("https://tidal.com/file").host)
        assertEquals("cdn.tidal.io", validator.validate("https://cdn.tidal.io/file").host)
    }

    @Test
    fun rejectsUnsafeUrls() {
        listOf(
            "http://audio-hls.tidal.com/file",
            "https://tidal.com.evil.example/file",
            "https://evil.example/file",
            "https://user:pass@audio-hls.tidal.com/file",
            "https://audio-hls.tidal.com:444/file",
        ).forEach { url ->
            assertThrows(DownloadException::class.java) { validator.validate(url) }
        }
    }
}
