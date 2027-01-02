package fr.resonance.android.data

class UserToken(val value: String) {
    override fun toString(): String = "UserToken(***)"
}

object TokenValidator {
    fun isValid(value: String): Boolean =
        value.length in 20..8192 && value.none { it.isWhitespace() }
}
