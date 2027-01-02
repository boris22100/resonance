package fr.resonance.android.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.core.content.edit
import java.security.KeyStore
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

interface CredentialStore {
    fun loadToken(): UserToken?
    fun saveToken(token: UserToken)
    fun clear()
}

class AndroidCredentialStore(context: Context) : CredentialStore {
    private val preferences = context.getSharedPreferences(PREFERENCES_NAME, Context.MODE_PRIVATE)

    @Synchronized
    override fun loadToken(): UserToken? {
        val encoded = preferences.getString(KEY_TOKEN, null) ?: return null
        return try {
            val payload = Base64.getDecoder().decode(encoded)
            if (payload.size <= IV_BYTES) return null
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(
                Cipher.DECRYPT_MODE,
                getOrCreateKey(),
                GCMParameterSpec(TAG_BITS, payload, 0, IV_BYTES),
            )
            val decrypted = cipher.doFinal(payload, IV_BYTES, payload.size - IV_BYTES)
            UserToken(decrypted.toString(Charsets.UTF_8))
        } catch (_: Exception) {
            null
        }
    }

    @Synchronized
    override fun saveToken(token: UserToken) {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val encrypted = cipher.doFinal(token.value.toByteArray(Charsets.UTF_8))
        val payload = cipher.iv + encrypted
        preferences.edit {
            putString(KEY_TOKEN, Base64.getEncoder().encodeToString(payload))
        }
    }

    @Synchronized
    override fun clear() {
        preferences.edit { remove(KEY_TOKEN) }
        val keyStore = KeyStore.getInstance(ANDROID_KEY_STORE).apply { load(null) }
        keyStore.deleteEntry(KEY_ALIAS)
    }

    private fun getOrCreateKey(): SecretKey {
        val keyStore = KeyStore.getInstance(ANDROID_KEY_STORE).apply { load(null) }
        (keyStore.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEY_STORE)
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setKeySize(256)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setUserAuthenticationRequired(false)
                .build(),
        )
        return generator.generateKey()
    }

    private companion object {
        const val PREFERENCES_NAME = "resonance_tidal_credentials"
        const val KEY_TOKEN = "tidal_user_token"
        const val KEY_ALIAS = "resonance_tidal_token_key"
        const val ANDROID_KEY_STORE = "AndroidKeyStore"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val IV_BYTES = 12
        const val TAG_BITS = 128
    }
}
