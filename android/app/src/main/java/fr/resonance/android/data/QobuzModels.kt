package fr.resonance.android.data

import kotlinx.serialization.Serializable

@Serializable
data class QobuzSearchResponse(
    val tracks: QobuzTracks = QobuzTracks(),
    val status: String? = null,
)

@Serializable
data class QobuzTracks(
    val items: List<QobuzTrack> = emptyList(),
)

@Serializable
data class QobuzTrack(
    val id: Long,
    val title: String,
    val version: String? = null,
    val duration: Int? = null,
    val streamable: Boolean = true,
    val performer: QobuzPerformer? = null,
    val artists: List<QobuzPerformer> = emptyList(),
    val album: QobuzAlbum? = null,
)

@Serializable
data class QobuzPerformer(
    val name: String? = null,
)

@Serializable
data class QobuzAlbum(
    val title: String? = null,
    val artist: QobuzPerformer? = null,
)

fun QobuzTrack.toTrack(): Track {
    val fullTitle = version
        ?.takeIf { it.isNotBlank() && !title.contains(it, ignoreCase = true) }
        ?.let { "$title ($it)" }
        ?: title
    val artistName = performer?.name
        ?: artists.mapNotNull { it.name }.filter { it.isNotBlank() }.joinToString(", ")
            .ifBlank { album?.artist?.name.orEmpty() }
    return Track(
        id = id,
        title = fullTitle,
        artist = artistName,
        album = album?.title.orEmpty(),
        durationSeconds = duration,
    )
}
