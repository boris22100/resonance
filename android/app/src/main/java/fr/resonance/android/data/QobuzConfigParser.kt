package fr.resonance.android.data

import java.util.Base64

object QobuzConfigParser {
    private val bundlePathRegex = Regex(
        "<script src=\"(/resources/\\d+\\.\\d+\\.\\d+-[a-z]\\d{3}/bundle\\.js)\"></script>",
    )
    private val appIdRegex = Regex(
        "production:\\{api:\\{appId:\"(\\d{9})\",appSecret:\"\\w{32}\"",
    )
    private val seedRegex = Regex(
        "[a-z]\\.initialSeed\\(\"([\\w=]+)\",window\\.utimezone\\.([a-z]+)\\)",
    )

    fun bundlePath(loginHtml: String): String =
        bundlePathRegex.find(loginHtml)?.groupValues?.get(1)
            ?: throw QobuzConfigException()

    fun parse(bundleHtml: String): QobuzConfig {
        try {
            val appId = appIdRegex.find(bundleHtml)?.groupValues?.get(1)
                ?: throw QobuzConfigException()
            val initial = linkedMapOf<String, MutableList<String>>()
            seedRegex.findAll(bundleHtml).forEach { match ->
                initial.getOrPut(match.groupValues[2]) { mutableListOf() }.add(match.groupValues[1])
            }
            val keys = initial.keys.toList()
            if (keys.size < 2) throw QobuzConfigException()
            val ordered = linkedMapOf<String, MutableList<String>>()
            ordered[keys[1]] = initial.getValue(keys[1])
            ordered[keys[0]] = initial.getValue(keys[0])
            keys.drop(2).forEach { key -> ordered[key] = initial.getValue(key) }
            val alternatives = ordered.keys.joinToString("|") { key ->
                key.replaceFirstChar { it.uppercase() }
            }
            val infoRegex = Regex(
                "name:\"\\w+/($alternatives)\",info:\"([\\w=]+)\",extras:\"([\\w=]+)\"",
            )
            infoRegex.findAll(bundleHtml).forEach { match ->
                ordered[match.groupValues[1].lowercase()]?.add(match.groupValues[2])
                ordered[match.groupValues[1].lowercase()]?.add(match.groupValues[3])
            }
            val secrets = ordered.values.map { parts ->
                val encoded = parts.joinToString("")
                if (encoded.length <= 44) throw QobuzConfigException()
                val decoded = Base64.getDecoder()
                    .decode(encoded.dropLast(44))
                    .toString(Charsets.UTF_8)
                if (decoded.length != 32) throw QobuzConfigException()
                decoded
            }.filter { it.isNotBlank() }
            if (secrets.isEmpty()) throw QobuzConfigException()
            return QobuzConfig(appId, secrets)
        } catch (_: IllegalArgumentException) {
            throw QobuzConfigException()
        }
    }
}
