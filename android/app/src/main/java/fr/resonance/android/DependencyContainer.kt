package fr.resonance.android

import android.content.Context
import fr.resonance.android.data.AndroidCredentialStore
import fr.resonance.android.data.DownloadRepository
import fr.resonance.android.data.TidalApi
import fr.resonance.android.data.TidalDownloadUrlValidator
import fr.resonance.android.download.WorkManagerDownloadEnqueuer
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

class DependencyContainer(context: Context) {
    val credentialStore = AndroidCredentialStore(context)
    val client = OkHttpClient.Builder()
        .followRedirects(false)
        .followSslRedirects(false)
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .build()
    val tidalApi = TidalApi(client)
    val downloadRepository = DownloadRepository(
        client,
        tidalApi,
        TidalDownloadUrlValidator(),
    )
    val downloadEnqueuer = WorkManagerDownloadEnqueuer(context)
}
