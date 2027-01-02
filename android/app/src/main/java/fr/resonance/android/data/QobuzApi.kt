package fr.resonance.android.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request

interface QobuzOperations {
    suspend fun connect(token: UserToken)
    suspend fun search(query: String, token: UserToken): List<Track>
}

interface DirectUrlProvider {
    suspend fun directDownloadUrl(trackId: Long, token: UserToken): SignedDownloadUrl
}

class QobuzApi(
    private val client: OkHttpClient,
    private val configProvider: QobuzConfigProvider,
    private val apiRoot: HttpUrl = "https://www.qobuz.com/api.json/0.2/".toHttpUrl(),
    private val clock: () -> Long = { System.currentTimeMillis() / 1000 },
) : QobuzOperations, DirectUrlProvider {
    private val json = Json { ignoreUnknownKeys = true }

    override suspend fun connect(token: UserToken): Unit = withContext(Dispatchers.IO) {
        val config = configProvider.get(refresh = true)
        val url = endpoint("user/get").newBuilder()
            .addQueryParameter("app_id", config.appId)
            .build()
        val response = get(url, config, token)
        if (response.code == 400) throw QobuzAuthException()
        if (response.code !in 200..299) throw QobuzResponseException(response.code)
        val payload = decodeObject(response.body)
        if (!payload.containsKey("id") && !payload.containsKey("user")) {
            throw QobuzAuthException()
        }
    }

    override suspend fun search(query: String, token: UserToken): List<Track> =
        withContext(Dispatchers.IO) {
            val cleaned = query.trim()
            if (cleaned.length !in 2..200) throw QobuzException("Recherche invalide")
            val config = configProvider.get()
            val url = endpoint("track/search").newBuilder()
                .addQueryParameter("app_id", config.appId)
                .addQueryParameter("query", cleaned)
                .addQueryParameter("limit", "20")
                .addQueryParameter("offset", "0")
                .build()
            val response = get(url, config, token)
            if (response.code !in 200..299) throw QobuzResponseException(response.code)
            val payload = try {
                json.decodeFromString(QobuzSearchResponse.serializer(), response.body.toString(Charsets.UTF_8))
            } catch (_: SerializationException) {
                throw QobuzException("Réponse Qobuz illisible")
            } catch (_: IllegalArgumentException) {
                throw QobuzException("Réponse Qobuz illisible")
            }
            if (payload.status == "error") throw QobuzException("Qobuz a refusé la recherche")
            payload.tracks.items.filter { it.streamable }.map { it.toTrack() }
        }

    override suspend fun directDownloadUrl(trackId: Long, token: UserToken): SignedDownloadUrl =
        withContext(Dispatchers.IO) {
            val config = configProvider.get()
            config.secrets.forEach { secret ->
                val timestamp = clock()
                val signature = QobuzSignature.trackFileUrl(
                    trackId = trackId,
                    formatId = MP3_FORMAT_ID,
                    intent = "stream",
                    timestamp = timestamp,
                    secret = secret,
                )
                val url = endpoint("track/getFileUrl").newBuilder()
                    .addQueryParameter("app_id", config.appId)
                    .addQueryParameter("track_id", trackId.toString())
                    .addQueryParameter("format_id", MP3_FORMAT_ID.toString())
                    .addQueryParameter("intent", "stream")
                    .addQueryParameter("request_ts", timestamp.toString())
                    .addQueryParameter("request_sig", signature)
                    .build()
                val response = get(url, config, token)
                if (response.code == 400) return@forEach
                if (response.code !in 200..299) throw QobuzResponseException(response.code)
                val payload = decodeObject(response.body)
                val directUrl = payload["url"]?.jsonPrimitive?.content
                if (!directUrl.isNullOrBlank()) return@withContext SignedDownloadUrl(directUrl)
            }
            throw QobuzConfigurationRejectedException()
        }

    private fun endpoint(path: String): HttpUrl =
        apiRoot.resolve(path) ?: throw QobuzConfigException()

    private fun get(url: HttpUrl, config: QobuzConfig, token: UserToken): LimitedResponse {
        val request = Request.Builder()
            .url(url)
            .header("X-App-Id", config.appId)
            .header("X-User-Auth-Token", token.value)
            .header("Accept", "application/json")
            .header("User-Agent", USER_AGENT)
            .get()
            .build()
        val response = executeLimited(client, request, MAX_API_BYTES)
        if (response.code == 401 || response.code == 403) throw QobuzAuthException()
        return response
    }

    private fun decodeObject(body: ByteArray): JsonObject {
        try {
            return json.parseToJsonElement(body.toString(Charsets.UTF_8)).jsonObject
        } catch (_: SerializationException) {
            throw QobuzException("Réponse Qobuz illisible")
        } catch (_: IllegalArgumentException) {
            throw QobuzException("Réponse Qobuz illisible")
        }
    }

    companion object {
        const val USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        private const val MP3_FORMAT_ID = 5
        private const val MAX_API_BYTES = 2_000_000L
    }
}
