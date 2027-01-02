package fr.resonance.android.data

import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import java.util.Base64

object TidalManifestParser {
    private val json = Json { ignoreUnknownKeys = true }

    fun parse(playback: TidalPlaybackInfo): AudioStream {
        if (playback.manifestMimeType != BTS_MIME) {
            throw UnsupportedStreamException("Ce manifest Tidal n’est pas encore pris en charge")
        }
        val decoded = try {
            Base64.getDecoder().decode(playback.manifest).toString(Charsets.UTF_8)
        } catch (_: IllegalArgumentException) {
            throw MusicConfigException()
        }
        val manifest = try {
            json.decodeFromString(TidalBtsManifest.serializer(), decoded)
        } catch (_: SerializationException) {
            throw MusicConfigException()
        } catch (_: IllegalArgumentException) {
            throw MusicConfigException()
        }
        if (!manifest.encryptionType.isNullOrBlank() && !manifest.encryptionType.equals("NONE", true)) {
            throw UnsupportedStreamException("Les manifests Tidal chiffrés ne sont pas pris en charge")
        }
        val firstUrl = manifest.urls.firstOrNull()?.takeIf { it.isNotBlank() }
            ?: throw MusicConfigException()
        val codecs = manifest.codecs
        val format = when {
            codecs.equals("flac", ignoreCase = true) -> AudioFormat("flac", "audio/flac")
            codecs.startsWith("mp4", ignoreCase = true) || codecs in DOLBY_CODECS ->
                AudioFormat("m4a", "audio/mp4")
            else -> throw UnsupportedStreamException("Codec Tidal non pris en charge")
        }
        return AudioStream(SignedDownloadUrl(firstUrl), format)
    }

    private val DOLBY_CODECS = setOf("eac3", "ac4")
    private const val BTS_MIME = "application/vnd.tidal.bts"
}
