package fr.resonance.android.download

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import fr.resonance.android.ResonanceApplication
import fr.resonance.android.data.AudioQuality
import fr.resonance.android.data.DownloadException
import fr.resonance.android.data.DownloadProgress
import fr.resonance.android.data.MediaStoreDownloadOutput
import fr.resonance.android.data.MusicNetworkException
import fr.resonance.android.data.MusicResponseException
import fr.resonance.android.data.Track
import kotlinx.coroutines.CancellationException

class DownloadWorker(
    context: Context,
    parameters: WorkerParameters,
) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result {
        val track = trackFrom(inputData)
        if (track.id <= 0) return Result.failure()
        val quality = AudioQuality.fromWire(inputData.getString(KEY_QUALITY))
        val dependencies = (applicationContext as ResonanceApplication).dependencies
        val token = dependencies.credentialStore.loadToken() ?: return Result.failure()
        val notifications = DownloadNotifications(applicationContext)
        val output = MediaStoreDownloadOutput(applicationContext.contentResolver)
        return try {
            setForegroundAsync(notifications.foregroundInfo(track, DownloadProgress(0, 0)))
            var lastPercent = -5
            dependencies.downloadRepository.download(track, token, quality, output) { progress ->
                val percent = if (progress.totalBytes > 0) {
                    (progress.bytes * 100 / progress.totalBytes).toInt()
                } else {
                    0
                }
                if (percent - lastPercent >= 5 || progress.bytes == progress.totalBytes) {
                    lastPercent = percent
                    setProgressAsync(
                        workDataOf(
                            KEY_PROGRESS_BYTES to progress.bytes,
                            KEY_PROGRESS_TOTAL to progress.totalBytes,
                        ),
                    )
                    setForegroundAsync(notifications.foregroundInfo(track, progress))
                }
            }
            notifications.complete(track)
            Result.success()
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            notifications.failed(track)
            when (error) {
                is DownloadException -> if (error.retryable) Result.retry() else Result.failure()
                is MusicNetworkException -> Result.retry()
                is MusicResponseException -> {
                    if (error.statusCode >= 500) Result.retry() else Result.failure()
                }
                else -> Result.failure()
            }
        }
    }

    private fun trackFrom(data: Data): Track = Track(
        id = data.getLong(KEY_ID, -1),
        title = data.getString(KEY_TITLE).orEmpty(),
        artist = data.getString(KEY_ARTIST).orEmpty(),
        album = data.getString(KEY_ALBUM).orEmpty(),
        durationSeconds = if (data.keyValueMap.containsKey(KEY_DURATION)) {
            data.getInt(KEY_DURATION, 0)
        } else {
            null
        },
    )

    companion object {
        const val KEY_ID = "track_id"
        const val KEY_TITLE = "track_title"
        const val KEY_ARTIST = "track_artist"
        const val KEY_ALBUM = "track_album"
        const val KEY_DURATION = "track_duration"
        const val KEY_QUALITY = "track_quality"
        const val KEY_PROGRESS_BYTES = "progress_bytes"
        const val KEY_PROGRESS_TOTAL = "progress_total"
    }
}
