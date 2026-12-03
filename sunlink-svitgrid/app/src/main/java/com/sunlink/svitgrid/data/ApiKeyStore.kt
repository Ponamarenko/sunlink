package com.sunlink.svitgrid.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/**
 * Stage 84 — API key for the protected backend.
 *
 * The key lives only in [EncryptedSharedPreferences] (AES-256-GCM values, key in
 * Android Keystore). It is never written to the plain `sunlink_settings` prefs,
 * never logged and never put into a URL. The in-memory copy is kept so the
 * OkHttp interceptor can add `X-API-Key` without touching disk on every call.
 *
 * If Keystore is unavailable (broken device state) the store degrades to
 * in-memory only for this process instead of crashing or falling back to
 * plaintext on disk.
 */
class ApiKeyStore private constructor(private val prefs: SharedPreferences?) {

    companion object {
        private const val TAG = "SunLinkApiKey"
        private const val FILE_NAME = "sunlink_secure_prefs"
        private const val KEY_API_KEY = "api_key"

        @Volatile private var instance: ApiKeyStore? = null

        fun get(context: Context): ApiKeyStore =
            instance ?: synchronized(this) {
                instance ?: ApiKeyStore(openEncryptedPrefs(context.applicationContext))
                    .also { instance = it }
            }

        /** Test/diagnostic hook: build a store over an injected prefs instance. */
        internal fun forTesting(prefs: SharedPreferences): ApiKeyStore = ApiKeyStore(prefs)

        /** Never expose the key; only whether one is configured. */
        fun redact(value: String?): String = if (value.isNullOrEmpty()) "" else "***"

        private fun openEncryptedPrefs(context: Context): SharedPreferences? = try {
            val masterKey = MasterKey.Builder(context)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            EncryptedSharedPreferences.create(
                context,
                FILE_NAME,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
            )
        } catch (e: Exception) {
            // Do not log the exception message: some Keystore errors echo key material.
            AppLog.w(TAG, "Encrypted storage unavailable (${e.javaClass.simpleName}); using memory only")
            null
        }
    }

    /** In-memory fallback so a Keystore failure does not lose the key mid-session. */
    @Volatile private var memoryKey: String = ""

    @Volatile private var cached: String? = null

    /** Current key or empty string. Reads disk once, then serves from memory. */
    val apiKey: String
        get() {
            cached?.let { return it }
            val stored = try { prefs?.getString(KEY_API_KEY, "") ?: "" } catch (e: Exception) { "" }
            val value = stored.ifEmpty { memoryKey }
            cached = value
            return value
        }

    val hasKey: Boolean get() = apiKey.isNotEmpty()

    /** Saves (or clears when blank) the key. Returns true when persisted to disk. */
    fun setApiKey(value: String): Boolean {
        val trimmed = value.trim()
        cached = trimmed
        memoryKey = trimmed
        val p = prefs ?: return false
        return try {
            // commit(), not apply(): the key must be on disk before the next request.
            if (trimmed.isEmpty()) p.edit().remove(KEY_API_KEY).commit()
            else p.edit().putString(KEY_API_KEY, trimmed).commit()
        } catch (e: Exception) {
            AppLog.w(TAG, "Failed to persist API key (${e.javaClass.simpleName})")
            false
        }
    }

    fun clear() {
        setApiKey("")
    }
}
