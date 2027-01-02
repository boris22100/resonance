package fr.resonance.android.data

import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

fun interface DownloadUrlValidator {
    fun validate(rawUrl: String): HttpUrl
}

class TidalDownloadUrlValidator : DownloadUrlValidator {
    override fun validate(rawUrl: String): HttpUrl {
        val url = rawUrl.toHttpUrlOrNull() ?: throw DownloadException("URL de téléchargement invalide")
        val allowed = ALLOWED_HOSTS.any { host ->
            url.host == host || url.host.endsWith(".$host")
        }
        if (
            url.scheme != "https" ||
            !allowed ||
            url.username.isNotEmpty() ||
            url.password.isNotEmpty() ||
            url.port != 443
        ) {
            throw DownloadException("URL de téléchargement non autorisée")
        }
        return url
    }

    private companion object {
        val ALLOWED_HOSTS = setOf("tidal.com", "tidal.io", "tidalhifi.com")
    }
}
