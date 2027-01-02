package fr.resonance.android.ui

import fr.resonance.android.data.CredentialStore
import fr.resonance.android.data.QobuzAuthException
import fr.resonance.android.data.QobuzOperations
import fr.resonance.android.data.Track
import fr.resonance.android.data.UserToken
import fr.resonance.android.download.DownloadEnqueuer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MainViewModelTest {
    private val dispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun successfulConnectionPersistsTokenAndClearsInput() = runTest(dispatcher) {
        val credentials = FakeCredentials()
        val operations = FakeOperations()
        val viewModel = MainViewModel(operations, credentials, FakeDownloads())
        viewModel.onTokenInputChange("x".repeat(61))
        viewModel.connect()
        advanceUntilIdle()
        assertTrue(viewModel.state.value.connected)
        assertEquals(1, credentials.saveCount)
        assertEquals("", viewModel.tokenInput.value)
        assertEquals(1, operations.connectCount)
    }

    @Test
    fun invalidTokenDoesNotCallNetworkOrPersist() = runTest(dispatcher) {
        val credentials = FakeCredentials()
        val operations = FakeOperations()
        val viewModel = MainViewModel(operations, credentials, FakeDownloads())
        viewModel.onTokenInputChange("short")
        viewModel.connect()
        advanceUntilIdle()
        assertEquals(0, operations.connectCount)
        assertEquals(0, credentials.saveCount)
        assertEquals("Jeton invalide", viewModel.state.value.error)
    }

    @Test
    fun rejectedConnectionDoesNotPersistOrDiscloseToken() = runTest(dispatcher) {
        val credentials = FakeCredentials()
        val operations = FakeOperations().apply { connectError = QobuzAuthException() }
        val viewModel = MainViewModel(operations, credentials, FakeDownloads())
        val secret = "s".repeat(61)
        viewModel.onTokenInputChange(secret)
        viewModel.connect()
        advanceUntilIdle()
        assertEquals(0, credentials.saveCount)
        assertFalse(viewModel.state.value.connected)
        assertFalse(viewModel.state.value.error.orEmpty().contains(secret))
    }

    @Test
    fun downloadEnqueuesOnlyTrackMetadata() = runTest(dispatcher) {
        val credentials = FakeCredentials().apply { token = UserToken("t".repeat(61)) }
        val downloads = FakeDownloads()
        val viewModel = MainViewModel(FakeOperations(), credentials, downloads)
        val track = Track(42, "Titre", "Artiste", "Album", 178)
        viewModel.download(track)
        assertEquals(listOf(track), downloads.tracks)
        assertFalse(downloads.tracks.toString().contains(credentials.token!!.value))
        assertTrue(viewModel.state.value.info.orEmpty().contains("Titre"))
    }

    @Test
    fun logoutClearsCredentialsAndState() = runTest(dispatcher) {
        val credentials = FakeCredentials().apply { token = UserToken("t".repeat(61)) }
        val viewModel = MainViewModel(FakeOperations(), credentials, FakeDownloads())
        viewModel.logout()
        assertNull(credentials.token)
        assertEquals(1, credentials.clearCount)
        assertFalse(viewModel.state.value.connected)
    }

    private class FakeCredentials : CredentialStore {
        var token: UserToken? = null
        var saveCount = 0
        var clearCount = 0

        override fun loadToken(): UserToken? = token

        override fun saveToken(token: UserToken) {
            this.token = token
            saveCount++
        }

        override fun clear() {
            token = null
            clearCount++
        }
    }

    private class FakeOperations : QobuzOperations {
        var connectCount = 0
        var connectError: Exception? = null

        override suspend fun connect(token: UserToken) {
            connectCount++
            connectError?.let { throw it }
        }

        override suspend fun search(query: String, token: UserToken): List<Track> = emptyList()
    }

    private class FakeDownloads : DownloadEnqueuer {
        val tracks = mutableListOf<Track>()

        override fun enqueue(track: Track) {
            tracks.add(track)
        }
    }
}
