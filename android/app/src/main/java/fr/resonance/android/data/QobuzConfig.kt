package fr.resonance.android.data

import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

class QobuzConfig(
    val appId: String,
    val secrets: List<String>,
) {
    override fun toString(): String = "QobuzConfig(***)"
}

interface QobuzConfigSource {
    suspend fun load(): QobuzConfig
}

class QobuzConfigProvider(
    private val loader: QobuzConfigSource,
) {
    private val mutex = Mutex()
    private var cached: QobuzConfig? = null

    suspend fun get(refresh: Boolean = false): QobuzConfig = mutex.withLock {
        if (refresh || cached == null) {
            cached = loader.load()
        }
        cached ?: throw QobuzConfigException()
    }
}
