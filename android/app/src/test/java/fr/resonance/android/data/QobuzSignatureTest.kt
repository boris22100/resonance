package fr.resonance.android.data

import org.junit.Assert.assertEquals
import org.junit.Test

class QobuzSignatureTest {
    @Test
    fun matchesLegacyTrackFileUrlSignature() {
        val signature = QobuzSignature.trackFileUrl(
            trackId = 42,
            formatId = 5,
            intent = "stream",
            timestamp = 1_700_000_000,
            secret = "test-secret",
        )
        assertEquals("c096df2db30c6ddb67325c652f32f916", signature)
    }
}
