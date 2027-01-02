package fr.resonance.android.data

import java.security.MessageDigest

object QobuzSignature {
    fun trackFileUrl(
        trackId: Long,
        formatId: Int,
        intent: String,
        timestamp: Long,
        secret: String,
    ): String {
        val raw = "trackgetFileUrlformat_id${formatId}intent${intent}track_id${trackId}${timestamp}${secret}"
        return MessageDigest.getInstance("MD5")
            .digest(raw.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
    }
}
