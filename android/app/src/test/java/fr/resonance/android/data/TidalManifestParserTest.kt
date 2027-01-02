package fr.resonance.android.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.util.Base64

class TidalManifestParserTest {
    @Test
    fun parsesFlacAndUsesFirstCompleteFileMirror() {
        val stream = TidalManifestParser.parse(
            playback(
                "application/vnd.tidal.bts",
                """{"mimeType":"audio/flac","codecs":"flac","encryptionType":"NONE","urls":["https://audio-hls.tidal.com/first","https://audio-hls.tidal.com/second"]}""",
            ),
        )
        assertEquals("https://audio-hls.tidal.com/first", stream.url.value)
        assertEquals(AudioFormat("flac", "audio/flac"), stream.format)
    }

    @Test
    fun parsesM4aCodecs() {
        val stream = TidalManifestParser.parse(
            playback(
                "application/vnd.tidal.bts",
                """{"mimeType":"audio/mp4","codecs":"mp4a.40.2","encryptionType":"NONE","urls":["https://audio-hls.tidal.com/file"]}""",
            ),
        )
        assertEquals(AudioFormat("m4a", "audio/mp4"), stream.format)
    }

    @Test
    fun rejectsEncryptedManifest() {
        assertThrows(UnsupportedStreamException::class.java) {
            TidalManifestParser.parse(
                playback(
                    "application/vnd.tidal.bts",
                    """{"codecs":"flac","encryptionType":"OLD","urls":["https://audio-hls.tidal.com/file"]}""",
                ),
            )
        }
    }

    @Test
    fun rejectsDashAndInvalidPayloads() {
        assertThrows(UnsupportedStreamException::class.java) {
            TidalManifestParser.parse(playback("application/dash+xml", "<MPD/>"))
        }
        assertThrows(MusicConfigException::class.java) {
            TidalManifestParser.parse(TidalPlaybackInfo("application/vnd.tidal.bts", "not-base64"))
        }
        assertThrows(MusicConfigException::class.java) {
            TidalManifestParser.parse(
                playback("application/vnd.tidal.bts", """{"codecs":"flac","urls":[]}"""),
            )
        }
    }

    @Test
    fun rejectsUnknownCodec() {
        assertThrows(UnsupportedStreamException::class.java) {
            TidalManifestParser.parse(
                playback(
                    "application/vnd.tidal.bts",
                    """{"codecs":"unknown","urls":["https://audio-hls.tidal.com/file"]}""",
                ),
            )
        }
    }

    private fun playback(mimeType: String, decoded: String): TidalPlaybackInfo = TidalPlaybackInfo(
        manifestMimeType = mimeType,
        manifest = Base64.getEncoder().encodeToString(decoded.toByteArray()),
    )
}
