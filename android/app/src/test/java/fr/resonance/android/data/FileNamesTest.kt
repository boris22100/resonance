package fr.resonance.android.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FileNamesTest {
    @Test
    fun createsBoundedNameWithoutTraversalOrControls() {
        val track = Track(
            id = Long.MAX_VALUE,
            title = "../../Titre\n" + "x".repeat(100),
            artist = "Artiste / Invité" + "y".repeat(100),
            album = "Album",
            durationSeconds = 60,
        )
        val name = FileNames.trackFileName(track)
        assertTrue(name.endsWith("-${Long.MAX_VALUE}.mp3"))
        assertFalse(name.contains(".."))
        assertFalse(name.contains("/"))
        assertFalse(name.contains("\n"))
        assertTrue(name.length <= 140)
    }
}
