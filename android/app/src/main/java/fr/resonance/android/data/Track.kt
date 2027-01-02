package fr.resonance.android.data

data class Track(
    val id: Long,
    val title: String,
    val artist: String,
    val album: String,
    val durationSeconds: Int?,
)
