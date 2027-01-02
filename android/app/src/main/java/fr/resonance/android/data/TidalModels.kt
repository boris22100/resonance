package fr.resonance.android.data

import kotlinx.serialization.Serializable

@Serializable
data class TidalSession(
    val userId: Long,
    val countryCode: String,
)

@Serializable
data class TidalSearchResponse(
    val tracks: TidalTracks = TidalTracks(),
)

@Serializable
data class TidalTracks(
    val items: List<TidalTrack> = emptyList(),
)

@Serializable
data class TidalTrack(
    val id: Long,
    val title: String,
    val version: String? = null,
    val duration: Int? = null,
    val allowStreaming: Boolean = false,
    val streamReady: Boolean = false,
    val artist: TidalArtist? = null,
    val artists: List<TidalArtist> = emptyList(),
    val album: TidalAlbum? = null,
)

@Serializable
data class TidalArtist(
    val name: String? = null,
)

@Serializable
data class TidalAlbum(
    val title: String? = null,
)

@Serializable
data class TidalPlaybackInfo(
    val manifestMimeType: String,
    val manifest: String,
    val audioQuality: String? = null,
)

@Serializable
data class TidalBtsManifest(
    val mimeType: String? = null,
    val codecs: String,
    val encryptionType: String? = null,
    val urls: List<String> = emptyList(),
)

fun TidalTrack.toTrack(): Track {
    val fullTitle = version
        ?.takeIf { it.isNotBlank() && !title.contains(it, ignoreCase = true) }
        ?.let { "$title ($it)" }
        ?: title
    val artistName = artist?.name
        ?: artists.mapNotNull { it.name }.filter { it.isNotBlank() }.joinToString(", ")
    return Track(
        id = id,
        title = fullTitle,
        artist = artistName,
        album = album?.title.orEmpty(),
        durationSeconds = duration,
    )
}
