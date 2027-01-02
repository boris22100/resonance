package fr.resonance.android.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import java.io.IOException
import java.io.OutputStream

class DownloadRepository(
    private val client: OkHttpClient,
    private val directUrlProvider: DirectUrlProvider,
    private val urlValidator: DownloadUrlValidator,
) {
    suspend fun download(
        track: Track,
        token: UserToken,
        output: DownloadOutput,
        onProgress: suspend (DownloadProgress) -> Unit,
    ): Long = withContext(Dispatchers.IO) {
        val signedUrl = directUrlProvider.directDownloadUrl(track.id, token)
        val url = urlValidator.validate(signedUrl.value)
        output.write(track, "audio/mpeg") { stream ->
            writeUrl(url, stream, onProgress)
        }
    }

    private suspend fun writeUrl(
        initialUrl: HttpUrl,
        stream: OutputStream,
        onProgress: suspend (DownloadProgress) -> Unit,
    ): Long {
        openDownload(initialUrl).use { response ->
            val body = response.body
            val total = body.contentLength()
            val source = body.source()
            val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
            var downloaded = 0L
            while (true) {
                val count = source.read(buffer)
                if (count == -1) break
                stream.write(buffer, 0, count)
                downloaded += count
                onProgress(DownloadProgress(downloaded, total))
            }
            stream.flush()
            onProgress(DownloadProgress(downloaded, downloaded))
            return downloaded
        }
    }

    private fun openDownload(initialUrl: HttpUrl): Response {
        var current = initialUrl
        repeat(MAX_REDIRECTS + 1) {
            val request = Request.Builder()
                .url(current)
                .header("Accept", "audio/mpeg,*/*")
                .header("User-Agent", QobuzApi.USER_AGENT)
                .get()
                .build()
            val response = try {
                client.newCall(request).execute()
            } catch (_: IOException) {
                throw DownloadException("Téléchargement interrompu", retryable = true)
            }
            if (response.code in 200..299) return response
            if (response.code in 300..399 && it < MAX_REDIRECTS) {
                val location = response.header("Location")
                response.close()
                val target = location?.let(current::resolve)
                    ?: throw DownloadException("Redirection de téléchargement invalide")
                current = urlValidator.validate(target.toString())
                return@repeat
            }
            response.close()
            throw DownloadException("Téléchargement refusé : HTTP ${response.code}")
        }
        throw DownloadException("Trop de redirections de téléchargement")
    }

    private companion object {
        const val MAX_REDIRECTS = 3
    }
}
