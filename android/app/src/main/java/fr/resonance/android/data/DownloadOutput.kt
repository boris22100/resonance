package fr.resonance.android.data

import android.content.ContentValues
import android.content.ContentResolver
import android.provider.MediaStore
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.io.OutputStream
import java.text.Normalizer

data class DownloadProgress(
    val bytes: Long,
    val totalBytes: Long,
)

interface DownloadOutput {
    suspend fun write(
        track: Track,
        mimeType: String,
        extension: String,
        block: suspend (OutputStream) -> Long,
    ): Long
}

class MediaStoreDownloadOutput(
    private val resolver: ContentResolver,
) : DownloadOutput {
    override suspend fun write(
        track: Track,
        mimeType: String,
        extension: String,
        block: suspend (OutputStream) -> Long,
    ): Long = withContext(Dispatchers.IO) {
        val values = ContentValues().apply {
            put(MediaStore.Audio.Media.DISPLAY_NAME, FileNames.trackFileName(track, extension))
            put(MediaStore.Audio.Media.MIME_TYPE, mimeType)
            put(MediaStore.Audio.Media.RELATIVE_PATH, "Music/Resonance")
            put(MediaStore.Audio.Media.IS_PENDING, 1)
        }
        val collection = MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        val uri = resolver.insert(collection, values) ?: throw DownloadException("Destination impossible")
        try {
            val stream = resolver.openOutputStream(uri, "w")
                ?: throw DownloadException("Destination impossible")
            val result = try {
                block(stream)
            } finally {
                stream.close()
            }
            val ready = ContentValues().apply {
                put(MediaStore.Audio.Media.IS_PENDING, 0)
            }
            if (resolver.update(uri, ready, null, null) != 1) {
                throw DownloadException("Finalisation du fichier impossible")
            }
            result
        } catch (error: CancellationException) {
            resolver.delete(uri, null, null)
            throw error
        } catch (error: DownloadException) {
            resolver.delete(uri, null, null)
            throw error
        } catch (_: IOException) {
            resolver.delete(uri, null, null)
            throw DownloadException("Téléchargement interrompu", retryable = true)
        } catch (_: Exception) {
            resolver.delete(uri, null, null)
            throw DownloadException("Écriture du fichier impossible")
        }
    }
}

object FileNames {
    fun trackFileName(track: Track, extension: String): String {
        if (extension !in SUPPORTED_EXTENSIONS) {
            throw DownloadException("Format audio non pris en charge")
        }
        val artist = sanitize(track.artist).take(50).ifBlank { "Artiste" }
        val title = sanitize(track.title).take(60).ifBlank { "Titre" }
        return "$artist-$title-${track.id}.$extension"
    }

    fun sanitize(value: String): String {
        val normalized = Normalizer.normalize(value, Normalizer.Form.NFKC)
        return normalized
            .map { char ->
                if (char.isLetterOrDigit() || char == ' ' || char == '-' || char == '_') char else '_'
            }
            .joinToString("")
            .trim()
            .replace(Regex("\\s+"), " ")
            .take(60)
            .trim()
    }

    private val SUPPORTED_EXTENSIONS = setOf("flac", "m4a")
}
