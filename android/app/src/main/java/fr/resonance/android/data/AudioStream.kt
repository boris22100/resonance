package fr.resonance.android.data

enum class AudioQuality(val wireValue: String) {
    HIGH("HIGH"),
    LOSSLESS("LOSSLESS");

    companion object {
        fun fromWire(value: String?): AudioQuality =
            entries.firstOrNull { it.wireValue == value } ?: LOSSLESS
    }
}

data class AudioFormat(
    val extension: String,
    val mimeType: String,
)

data class AudioStream(
    val url: SignedDownloadUrl,
    val format: AudioFormat,
)

interface StreamProvider {
    suspend fun stream(trackId: Long, token: UserToken, quality: AudioQuality): AudioStream
}
