package fr.resonance.android.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request

class QobuzConfigLoader(
    private val client: OkHttpClient,
    private val playerBaseUrl: HttpUrl = "https://play.qobuz.com/".toHttpUrl(),
) : QobuzConfigSource {
    override suspend fun load(): QobuzConfig = withContext(Dispatchers.IO) {
        val loginUrl = playerBaseUrl.resolve("login") ?: throw QobuzConfigException()
        val login = getFollowingPlayerRedirects(loginUrl)
        val loginHtml = login.body.toString(Charsets.UTF_8)
        val path = QobuzConfigParser.bundlePath(loginHtml)
        val bundleUrl = playerBaseUrl.resolve(path.removePrefix("/"))
            ?: throw QobuzConfigException()
        val bundle = getFollowingPlayerRedirects(bundleUrl)
        QobuzConfigParser.parse(bundle.body.toString(Charsets.UTF_8))
    }

    private fun getFollowingPlayerRedirects(initialUrl: HttpUrl): LimitedResponse {
        var current = initialUrl
        repeat(5) {
            val request = Request.Builder()
                .url(current)
                .header("Accept", "text/html,application/xhtml+xml")
                .header("User-Agent", QobuzApi.USER_AGENT)
                .get()
                .build()
            val response = executeLimited(client, request, MAX_BUNDLE_BYTES)
            if (response.code !in 300..399) {
                if (response.code != 200) throw QobuzResponseException(response.code)
                return response
            }
            val location = response.headers["Location"] ?: throw QobuzConfigException()
            val target = current.resolve(location) ?: throw QobuzConfigException()
            if (
                target.scheme != current.scheme ||
                target.host != current.host ||
                target.port != current.port ||
                target.username.isNotEmpty() ||
                target.password.isNotEmpty()
            ) {
                throw QobuzConfigException()
            }
            current = target
        }
        throw QobuzConfigException()
    }

    private companion object {
        const val MAX_BUNDLE_BYTES = 15_000_000L
    }
}
