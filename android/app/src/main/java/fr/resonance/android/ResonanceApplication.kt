package fr.resonance.android

import android.app.Application

class ResonanceApplication : Application() {
    lateinit var dependencies: DependencyContainer
        private set

    override fun onCreate() {
        super.onCreate()
        dependencies = DependencyContainer(this)
    }
}
