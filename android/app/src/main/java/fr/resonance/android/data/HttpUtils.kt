package fr.resonance.android.data

import okhttp3.Headers
import okhttp3.OkHttpClient
import okhttp3.Request
import okio.Buffer

internal class LimitedResponse(
    val code: Int,
    val headers: Headers,
    val body: ByteArray,
) {
    override fun toString(): String = "LimitedResponse(code=$code)"
}

internal fun executeLimited(
    client: OkHttpClient,
    request: Request,
    maxBytes: Long,
): LimitedResponse {
    try {
        client.newCall(request).execute().use { response ->
            val body = response.body
            if (body.contentLength() > maxBytes) {
                throw MusicException("Réponse trop volumineuse")
            }
            val buffer = Buffer()
            val source = body.source()
            while (buffer.size <= maxBytes) {
                val remaining = maxBytes + 1 - buffer.size
                val count = source.read(buffer, minOf(8192L, remaining))
                if (count == -1L) break
            }
            if (buffer.size > maxBytes) {
                throw MusicException("Réponse trop volumineuse")
            }
            return LimitedResponse(response.code, response.headers, buffer.readByteArray())
        }
    } catch (error: MusicException) {
        throw error
    } catch (_: Exception) {
        throw MusicNetworkException()
    }
}
