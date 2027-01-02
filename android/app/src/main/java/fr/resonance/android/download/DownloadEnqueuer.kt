package fr.resonance.android.download

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.WorkManager
import fr.resonance.android.data.AudioQuality
import fr.resonance.android.data.Track
import java.util.concurrent.TimeUnit

fun interface DownloadEnqueuer {
    fun enqueue(track: Track, quality: AudioQuality)
}

class WorkManagerDownloadEnqueuer(context: Context) : DownloadEnqueuer {
    private val workManager = WorkManager.getInstance(context)

    override fun enqueue(track: Track, quality: AudioQuality) {
        val input = Data.Builder()
            .putLong(DownloadWorker.KEY_ID, track.id)
            .putString(DownloadWorker.KEY_TITLE, track.title)
            .putString(DownloadWorker.KEY_ARTIST, track.artist)
            .putString(DownloadWorker.KEY_ALBUM, track.album)
            .putString(DownloadWorker.KEY_QUALITY, quality.wireValue)
            .apply {
                track.durationSeconds?.let { putInt(DownloadWorker.KEY_DURATION, it) }
            }
            .build()
        val request = OneTimeWorkRequestBuilder<DownloadWorker>()
            .setInputData(input)
            .setConstraints(
                Constraints.Builder()
                    .setRequiredNetworkType(NetworkType.CONNECTED)
                    .build(),
            )
            .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .build()
        workManager.enqueueUniqueWork(
            "tidal-download-${track.id}-${quality.wireValue}",
            ExistingWorkPolicy.KEEP,
            request,
        )
    }
}
