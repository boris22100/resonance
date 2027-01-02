package fr.resonance.android.data

class UserToken(val value: String) {
    override fun toString(): String = "UserToken(***)"
}

object TokenValidator {
    fun isValid(value: String): Boolean =
        value.length in 61..4096 && value.none { it.isWhitespace() }
}
