package fr.resonance.android.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import fr.resonance.android.DependencyContainer
import fr.resonance.android.data.AudioQuality
import fr.resonance.android.data.CredentialStore
import fr.resonance.android.data.MusicAuthException
import fr.resonance.android.data.MusicConfigException
import fr.resonance.android.data.MusicNetworkException
import fr.resonance.android.data.MusicOperations
import fr.resonance.android.data.TokenValidator
import fr.resonance.android.data.Track
import fr.resonance.android.data.UserToken
import fr.resonance.android.download.DownloadEnqueuer
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class UiState(
    val connected: Boolean = false,
    val busy: Boolean = false,
    val results: List<Track> = emptyList(),
    val error: String? = null,
    val info: String? = null,
)

class MainViewModel(
    private val operations: MusicOperations,
    private val credentials: CredentialStore,
    private val downloads: DownloadEnqueuer,
) : ViewModel() {
    private val mutableState = MutableStateFlow(
        UiState(connected = credentials.loadToken() != null),
    )
    val state: StateFlow<UiState> = mutableState.asStateFlow()

    private val mutableTokenInput = MutableStateFlow("")
    val tokenInput: StateFlow<String> = mutableTokenInput.asStateFlow()

    private val mutableQuery = MutableStateFlow("")
    val query: StateFlow<String> = mutableQuery.asStateFlow()

    private val mutableQuality = MutableStateFlow(AudioQuality.LOSSLESS)
    val quality: StateFlow<AudioQuality> = mutableQuality.asStateFlow()

    fun onTokenInputChange(value: String) {
        mutableTokenInput.value = value.filterNot { it.isWhitespace() }.take(8192)
    }

    fun onQueryChange(value: String) {
        mutableQuery.value = value.take(200)
    }

    fun onQualityChange(value: AudioQuality) {
        mutableQuality.value = value
    }

    fun connect() {
        if (mutableState.value.busy) return
        val token = UserToken(mutableTokenInput.value)
        if (!TokenValidator.isValid(token.value)) {
            mutableState.update { it.copy(error = "Jeton invalide") }
            return
        }
        mutableState.update { it.copy(busy = true, error = null, info = null) }
        viewModelScope.launch {
            try {
                operations.connect(token)
                credentials.saveToken(token)
                mutableTokenInput.value = ""
                mutableState.update { it.copy(connected = true, busy = false) }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                mutableState.update {
                    it.copy(busy = false, connected = false, error = messageFor(error))
                }
            }
        }
    }

    fun search() {
        if (mutableState.value.busy) return
        val token = credentials.loadToken()
        if (token == null) {
            mutableState.update { it.copy(connected = false, error = "Connectez votre compte Tidal") }
            return
        }
        val cleaned = mutableQuery.value.trim()
        if (cleaned.length !in 2..200) {
            mutableState.update { it.copy(error = "Saisissez au moins 2 caractères") }
            return
        }
        mutableState.update { it.copy(busy = true, error = null, info = null) }
        viewModelScope.launch {
            try {
                val results = operations.search(cleaned, token)
                mutableState.update {
                    it.copy(
                        busy = false,
                        results = results,
                        info = if (results.isEmpty()) "Aucun titre disponible" else null,
                    )
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                mutableState.update {
                    it.copy(
                        busy = false,
                        connected = error !is MusicAuthException,
                        error = messageFor(error),
                    )
                }
            }
        }
    }

    fun download(track: Track) {
        if (credentials.loadToken() == null) {
            mutableState.update { it.copy(connected = false, error = "Connectez votre compte Tidal") }
            return
        }
        val quality = mutableQuality.value
        downloads.enqueue(track, quality)
        mutableState.update { it.copy(info = "Téléchargement ${quality.wireValue} programmé : ${track.title}") }
    }

    fun logout() {
        credentials.clear()
        mutableTokenInput.value = ""
        mutableQuery.value = ""
        mutableState.value = UiState()
    }

    private fun messageFor(error: Exception): String = when (error) {
        is MusicAuthException -> "Jeton refusé ou expiré. Reconnectez votre compte."
        is MusicConfigException -> "Réponse Tidal incompatible. Réessayez plus tard."
        is MusicNetworkException -> "Tidal inaccessible. Vérifiez votre connexion."
        else -> "Opération impossible. Réessayez."
    }
}

class MainViewModelFactory(
    private val dependencies: DependencyContainer,
) : ViewModelProvider.Factory {
    override fun <T : ViewModel> create(modelClass: Class<T>): T {
        if (modelClass.isAssignableFrom(MainViewModel::class.java)) {
            @Suppress("UNCHECKED_CAST")
            return MainViewModel(
                dependencies.tidalApi,
                dependencies.credentialStore,
                dependencies.downloadEnqueuer,
            ) as T
        }
        throw IllegalArgumentException("ViewModel inconnu")
    }
}
