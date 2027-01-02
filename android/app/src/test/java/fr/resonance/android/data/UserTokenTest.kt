package fr.resonance.android.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UserTokenTest {
    @Test
    fun validatesLengthAndWhitespace() {
        assertTrue(TokenValidator.isValid("x".repeat(61)))
        assertTrue(TokenValidator.isValid("x".repeat(4096)))
        assertFalse(TokenValidator.isValid("x".repeat(60)))
        assertFalse(TokenValidator.isValid("x".repeat(4097)))
        assertFalse(TokenValidator.isValid("x".repeat(60) + " "))
    }

    @Test
    fun redactsToString() {
        val token = UserToken("sensitive-value")
        assertFalse(token.toString().contains("sensitive-value"))
    }
}
