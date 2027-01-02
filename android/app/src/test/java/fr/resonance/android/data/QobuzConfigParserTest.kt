package fr.resonance.android.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Test
import java.util.Base64

class QobuzConfigParserTest {
    @Test
    fun parsesCurrentBundleWithoutDisclosingSecrets() {
        val bundle = buildString {
            append(segment('A', "paris", "Paris"))
            append(segment('B', "london", "London"))
            append(segment('C', "tokyo", "Tokyo"))
            append("production:{api:{appId:\"123456789\",appSecret:\"")
            append("x".repeat(32))
            append("\"}}")
        }
        val config = QobuzConfigParser.parse(bundle)
        assertEquals("123456789", config.appId)
        assertEquals(
            listOf("B".repeat(32), "A".repeat(32), "C".repeat(32)),
            config.secrets,
        )
        assertFalse(config.toString().contains("A".repeat(32)))
        assertFalse(config.toString().contains(config.appId))
    }

    @Test
    fun extractsBundlePath() {
        val html = "<script src=\"/resources/1.2.3-a123/bundle.js\"></script>"
        assertEquals("/resources/1.2.3-a123/bundle.js", QobuzConfigParser.bundlePath(html))
    }

    @Test
    fun rejectsIncompatibleBundle() {
        assertThrows(QobuzConfigException::class.java) {
            QobuzConfigParser.parse("{}")
        }
        assertThrows(QobuzConfigException::class.java) {
            QobuzConfigParser.bundlePath("<html></html>")
        }
    }

    private fun segment(secretChar: Char, timezone: String, displayTimezone: String): String {
        val secret = secretChar.toString().repeat(32)
        val encoded = Base64.getEncoder().encodeToString(secret.toByteArray()) + "X".repeat(44)
        val seed = encoded.substring(0, 20)
        val info = encoded.substring(20, 40)
        val extras = encoded.substring(40)
        return "a.initialSeed(\"$seed\",window.utimezone.$timezone)\n" +
            "name:\"Player/$displayTimezone\",info:\"$info\",extras:\"$extras\"\n"
    }
}
