package fr.resonance.android.ui

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import fr.resonance.android.R
import fr.resonance.android.data.AudioQuality
import fr.resonance.android.data.TokenValidator
import fr.resonance.android.data.Track

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ResonanceApp(viewModel: MainViewModel) {
    val state by viewModel.state.collectAsState()
    val token by viewModel.tokenInput.collectAsState()
    val query by viewModel.query.collectAsState()
    val quality by viewModel.quality.collectAsState()
    Scaffold(
        modifier = Modifier.fillMaxSize(),
        topBar = { TopAppBar(title = { Text(stringResource(R.string.app_name)) }) },
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(
                text = stringResource(R.string.mvp_description),
                style = MaterialTheme.typography.bodyMedium,
            )
            NotificationPermissionAction()
            if (state.connected) {
                ConnectedContent(
                    query = query,
                    quality = quality,
                    state = state,
                    onQueryChange = viewModel::onQueryChange,
                    onQualityChange = viewModel::onQualityChange,
                    onSearch = viewModel::search,
                    onDownload = viewModel::download,
                    onLogout = viewModel::logout,
                )
            } else {
                ConnectionContent(
                    token = token,
                    busy = state.busy,
                    onTokenChange = viewModel::onTokenInputChange,
                    onConnect = viewModel::connect,
                )
            }
            if (state.busy) {
                CircularProgressIndicator()
            }
            state.error?.let { error ->
                Text(text = error, color = MaterialTheme.colorScheme.error)
            }
            state.info?.let { info ->
                Text(text = info, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

@Composable
private fun ConnectionContent(
    token: String,
    busy: Boolean,
    onTokenChange: (String) -> Unit,
    onConnect: () -> Unit,
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(text = stringResource(R.string.connection_title), style = MaterialTheme.typography.titleLarge)
            Text(text = stringResource(R.string.token_help), style = MaterialTheme.typography.bodySmall)
            OutlinedTextField(
                value = token,
                onValueChange = onTokenChange,
                modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.token_label)) },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(
                    keyboardType = KeyboardType.Password,
                    imeAction = ImeAction.Done,
                ),
                keyboardActions = KeyboardActions(onDone = { onConnect() }),
            )
            Button(
                onClick = onConnect,
                enabled = !busy && TokenValidator.isValid(token),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(stringResource(R.string.connect_action))
            }
        }
    }
}

@Composable
private fun ConnectedContent(
    query: String,
    quality: AudioQuality,
    state: UiState,
    onQueryChange: (String) -> Unit,
    onQualityChange: (AudioQuality) -> Unit,
    onSearch: () -> Unit,
    onDownload: (Track) -> Unit,
    onLogout: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(text = stringResource(R.string.connected_account), style = MaterialTheme.typography.titleLarge)
        TextButton(onClick = onLogout) { Text(stringResource(R.string.logout_action)) }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(
            selected = quality == AudioQuality.LOSSLESS,
            onClick = { onQualityChange(AudioQuality.LOSSLESS) },
            label = { Text(stringResource(R.string.quality_lossless)) },
        )
        FilterChip(
            selected = quality == AudioQuality.HIGH,
            onClick = { onQualityChange(AudioQuality.HIGH) },
            label = { Text(stringResource(R.string.quality_high)) },
        )
    }
    OutlinedTextField(
        value = query,
        onValueChange = onQueryChange,
        modifier = Modifier.fillMaxWidth(),
        label = { Text(stringResource(R.string.search_label)) },
        singleLine = true,
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions(onSearch = { onSearch() }),
    )
    Button(
        onClick = onSearch,
        enabled = !state.busy && query.trim().length >= 2,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Text(stringResource(R.string.search_action))
    }
    state.results.forEach { track ->
        TrackCard(track = track, onDownload = { onDownload(track) })
    }
}

@Composable
private fun TrackCard(
    track: Track,
    onDownload: () -> Unit,
) {
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Text(text = track.title, style = MaterialTheme.typography.titleMedium)
            Text(text = track.artist, style = MaterialTheme.typography.bodyMedium)
            if (track.album.isNotBlank()) {
                Text(text = track.album, style = MaterialTheme.typography.bodySmall)
            }
            track.durationSeconds?.let { duration ->
                Text(text = formatDuration(duration), style = MaterialTheme.typography.bodySmall)
            }
            Button(onClick = onDownload, modifier = Modifier.fillMaxWidth()) {
                Text(stringResource(R.string.download_action))
            }
        }
    }
}

@Composable
private fun NotificationPermissionAction() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
    val context = LocalContext.current
    var granted by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
                PackageManager.PERMISSION_GRANTED,
        )
    }
    if (granted) return
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        granted = it
    }
    TextButton(onClick = { launcher.launch(Manifest.permission.POST_NOTIFICATIONS) }) {
        Text(stringResource(R.string.notification_permission))
    }
}

private fun formatDuration(seconds: Int): String =
    "%d:%02d".format(seconds / 60, seconds % 60)
