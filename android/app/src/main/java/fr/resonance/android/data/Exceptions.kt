package fr.resonance.android.data

open class MusicException(message: String) : Exception(message)

class MusicAuthException : MusicException("Jeton Tidal refusé")

class MusicNetworkException : MusicException("Tidal inaccessible")

class MusicConfigException : MusicException("Réponse Tidal incompatible")

class MusicResponseException(val statusCode: Int) : MusicException("Tidal : HTTP $statusCode")

class UnsupportedStreamException(message: String) : MusicException(message)

open class DownloadException(message: String, val retryable: Boolean = false) : Exception(message)
