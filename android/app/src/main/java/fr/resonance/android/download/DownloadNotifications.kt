package fr.resonance.android.download

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.ForegroundInfo
import fr.resonance.android.MainActivity
import fr.resonance.android.data.DownloadProgress
import fr.resonance.android.data.Track

class DownloadNotifications(context: Context) {
    private val appContext = context.applicationContext

    init {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Téléchargements",
                NotificationManager.IMPORTANCE_LOW,
            )
            appContext.getSystemService(NotificationManager::class.java)
                .createNotificationChannel(channel)
        }
    }

    fun foregroundInfo(track: Track, progress: DownloadProgress): ForegroundInfo =
        ForegroundInfo(notificationId(track), progress(track, progress))

    fun progress(track: Track, progress: DownloadProgress): Notification {
        val indeterminate = progress.totalBytes <= 0
        val percent = if (indeterminate) 0 else {
            (progress.bytes * 100 / progress.totalBytes).coerceIn(0, 100).toInt()
        }
        return base(track)
            .setContentTitle("Téléchargement en cours")
            .setProgress(100, percent, indeterminate)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .build()
    }

    fun complete(track: Track) {
        val notification = base(track)
            .setContentTitle("Téléchargement terminé")
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setAutoCancel(true)
            .setOngoing(false)
            .build()
        notify(track, notification)
    }

    fun failed(track: Track) {
        val notification = base(track)
            .setContentTitle("Téléchargement interrompu")
            .setContentText("Ouvrez Resonance pour réessayer")
            .setAutoCancel(true)
            .setOngoing(false)
            .build()
        notify(track, notification)
    }

    private fun base(track: Track): NotificationCompat.Builder {
        val intent = Intent(appContext, MainActivity::class.java)
        val pendingIntent = PendingIntent.getActivity(
            appContext,
            0,
            intent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        return NotificationCompat.Builder(appContext, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle(track.title)
            .setContentText(track.artist)
            .setContentIntent(pendingIntent)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
    }

    private fun notify(track: Track, notification: Notification) {
        if (
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(appContext, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        NotificationManagerCompat.from(appContext).notify(notificationId(track), notification)
    }

    private fun notificationId(track: Track): Int = 4_000 + (track.id % 10_000).toInt()

    private companion object {
        const val CHANNEL_ID = "resonance_downloads"
    }
}
