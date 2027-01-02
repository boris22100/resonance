package fr.resonance.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import fr.resonance.android.ui.MainViewModel
import fr.resonance.android.ui.MainViewModelFactory
import fr.resonance.android.ui.ResonanceApp
import fr.resonance.android.ui.ResonanceTheme

class MainActivity : ComponentActivity() {
    private val viewModel: MainViewModel by viewModels {
        MainViewModelFactory((application as ResonanceApplication).dependencies)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            ResonanceTheme {
                ResonanceApp(viewModel)
            }
        }
    }
}
