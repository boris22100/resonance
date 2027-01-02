package fr.resonance.android.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request

interface MusicOperations {
    suspend fun connect(token: UserToken)
    suspend fun search(query: String, token: UserToken): List<Track>
}

class TidalApi(
    private val client: OkHttpClient,
    private val apiRoot: HttpUrl = "https://api.tidal.com/v1/".toHttpUrl(),
) : MusicOperations, StreamProvider {
    private val json = Json { ignoreUnknownKeys = true }

    @Volatile
    private var cachedCountryCode: String? = null

    override suspend fun connect(token: UserToken): Unit = withContext(Dispatchers.IO) {
        cachedCountryCode = requestSession(token).countryCode
    }

    override suspend fun search(query: String, token: UserToken): List<Track> =
        withContext(Dispatchers.IO) {
            val cleaned = query.trim()
            if (cleaned.length !in 2..200) throw MusicException("Recherche invalide")
            val url = endpoint("search").newBuilder()
                .addQueryParameter("countryCode", countryCode(token))
                .addQueryParameter("query", cleaned)
                .build()
            val response = get(url, token)
            if (response.code != 200) throw MusicResponseException(response.code)
            val payload = decode(response.body, TidalSearchResponse.serializer())
            payload.tracks.items
                .filter { it.allowStreaming && it.streamReady }
                .take(20)
                .map { it.toTrack() }
        }

    override suspend fun stream(
        trackId: Long,
        token: UserToken,
        quality: AudioQuality,
    ): AudioStream = withContext(Dispatchers.IO) {
        if (trackId <= 0) throw MusicException("Titre invalide")
        val url = endpoint("tracks/$trackId/playbackinfopostpaywall").newBuilder()
            .addQueryParameter("audioquality", quality.wireValue)
            .addQueryParameter("playbackmode", "STREAM")
            .addQueryParameter("assetpresentation", "FULL")
            .build()
        val response = get(url, token)
        if (response.code != 200) throw MusicResponseException(response.code)
        val playback = decode(response.body, TidalPlaybackInfo.serializer())
        TidalManifestParser.parse(playback)
    }

    private fun countryCode(token: UserToken): String {
        cachedCountryCode?.let { return it }
        val country = requestSession(token).countryCode
        cachedCountryCode = country
        return country
    }

    private fun requestSession(token: UserToken): TidalSession {
        val response = get(endpoint("sessions"), token)
        if (response.code != 200) throw MusicResponseException(response.code)
        return decode(response.body, TidalSession.serializer()).also { session ->
            if (session.userId <= 0 || session.countryCode.isBlank()) {
                throw MusicConfigException()
            }
        }
    }

    private fun endpoint(path: String): HttpUrl =
        apiRoot.resolve(path) ?: throw MusicConfigException()

    private fun get(url: HttpUrl, token: UserToken): LimitedResponse {
        val request = Request.Builder()
            .url(url)
            .header("Authorization", "Bearer ${token.value}")
            .header("Accept", "application/json")
            .header("User-Agent", USER_AGENT)
            .get()
            .build()
        val response = executeLimited(client, request, MAX_API_BYTES)
        if (response.code == 401 || response.code == 403) throw MusicAuthException()
        return response
    }

    private fun <T> decode(body: ByteArray, serializer: KSerializer<T>): T {
        try {
            return json.decodeFromString(serializer, body.toString(Charsets.UTF_8))
        } catch (_: SerializationException) {
            throw MusicConfigException()
        } catch (_: IllegalArgumentException) {
            throw MusicConfigException()
        }
    }

    companion object {
        const val USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        private const val MAX_API_BYTES = 2_000_000L
    }
}
