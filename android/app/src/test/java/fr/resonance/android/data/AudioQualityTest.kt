package fr.resonance.android.data

import org.junit.Assert.assertEquals
import org.junit.Test

class AudioQualityTest {
    @Test
    fun defaultsToLosslessAndReadsSupportedWireValues() {
        assertEquals(AudioQuality.LOSSLESS, AudioQuality.fromWire(null))
        assertEquals(AudioQuality.LOSSLESS, AudioQuality.fromWire("unknown"))
        assertEquals(AudioQuality.HIGH, AudioQuality.fromWire("HIGH"))
        assertEquals(AudioQuality.LOSSLESS, AudioQuality.fromWire("LOSSLESS"))
    }
}
