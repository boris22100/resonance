package fr.resonance.android.data

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UserTokenTest {
    @Test
    fun validatesLengthAndWhitespace() {
        assertTrue(TokenValidator.isValid("x".repeat(20)))
        assertTrue(TokenValidator.isValid("x".repeat(8192)))
        assertFalse(TokenValidator.isValid("x".repeat(19)))
        assertFalse(TokenValidator.isValid("x".repeat(8193)))
        assertFalse(TokenValidator.isValid("x".repeat(19) + " "))
    }

    @Test
    fun redactsToString() {
        val token = UserToken("sensitive-value")
        assertFalse(token.toString().contains("sensitive-value"))
    }
}
