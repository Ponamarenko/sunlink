package com.sunlink.svitgrid.data

import android.content.SharedPreferences
import org.junit.Assert.*
import org.junit.Test

/**
 * Stage 84 — API key store semantics over an in-memory prefs double.
 * Keystore/EncryptedSharedPreferences itself is Android framework code and is
 * exercised on device; here we verify the store never leaks or loses the key.
 */
class ApiKeyStoreTest {

    private class MemoryPrefs : SharedPreferences {
        val map = LinkedHashMap<String, Any?>()
        var commits = 0
        override fun getAll(): MutableMap<String, *> = map
        override fun getString(key: String?, defValue: String?): String? = map[key] as String? ?: defValue
        override fun getStringSet(key: String?, defValues: MutableSet<String>?): MutableSet<String>? = defValues
        override fun getInt(key: String?, defValue: Int): Int = defValue
        override fun getLong(key: String?, defValue: Long): Long = defValue
        override fun getFloat(key: String?, defValue: Float): Float = defValue
        override fun getBoolean(key: String?, defValue: Boolean): Boolean = defValue
        override fun contains(key: String?): Boolean = map.containsKey(key)
        override fun edit(): SharedPreferences.Editor = Editor(this)
        override fun registerOnSharedPreferenceChangeListener(l: SharedPreferences.OnSharedPreferenceChangeListener?) {}
        override fun unregisterOnSharedPreferenceChangeListener(l: SharedPreferences.OnSharedPreferenceChangeListener?) {}

        private class Editor(private val prefs: MemoryPrefs) : SharedPreferences.Editor {
            private val pending = LinkedHashMap<String, Any?>()
            private val removals = mutableSetOf<String>()
            private var clear = false
            override fun putString(key: String, value: String?) = apply { pending[key] = value }
            override fun putStringSet(key: String, values: MutableSet<String>?) = apply { pending[key] = values }
            override fun putInt(key: String, value: Int) = apply { pending[key] = value }
            override fun putLong(key: String, value: Long) = apply { pending[key] = value }
            override fun putFloat(key: String, value: Float) = apply { pending[key] = value }
            override fun putBoolean(key: String, value: Boolean) = apply { pending[key] = value }
            override fun remove(key: String) = apply { removals.add(key) }
            override fun clear() = apply { clear = true }
            override fun commit(): Boolean { applyChanges(); prefs.commits++; return true }
            override fun apply() = applyChanges()
            private fun applyChanges() {
                if (clear) prefs.map.clear()
                removals.forEach { prefs.map.remove(it) }
                pending.forEach { (k, v) -> if (v == null) prefs.map.remove(k) else prefs.map[k] = v }
            }
        }
    }

    @Test
    fun `empty store reports no key and empty string`() {
        val store = ApiKeyStore.forTesting(MemoryPrefs())
        assertEquals("", store.apiKey)
        assertFalse(store.hasKey)
    }

    @Test
    fun `setApiKey persists with commit and trims whitespace`() {
        val prefs = MemoryPrefs()
        val store = ApiKeyStore.forTesting(prefs)
        assertTrue(store.setApiKey("  my-secret  "))
        assertEquals("my-secret", store.apiKey)
        assertTrue(store.hasKey)
        assertEquals("my-secret", prefs.getString("api_key", null))
        assertEquals("commit() must be used so the key is on disk before the next request", 1, prefs.commits)
    }

    @Test
    fun `clear removes the key from memory and disk`() {
        val prefs = MemoryPrefs()
        val store = ApiKeyStore.forTesting(prefs)
        store.setApiKey("k")
        store.clear()
        assertEquals("", store.apiKey)
        assertFalse(store.hasKey)
        assertFalse(prefs.contains("api_key"))
    }

    @Test
    fun `blank input clears the key`() {
        val store = ApiKeyStore.forTesting(MemoryPrefs())
        store.setApiKey("k")
        store.setApiKey("   ")
        assertFalse(store.hasKey)
    }

    @Test
    fun `key survives a new store instance over the same prefs`() {
        val prefs = MemoryPrefs()
        ApiKeyStore.forTesting(prefs).setApiKey("persisted")
        assertEquals("persisted", ApiKeyStore.forTesting(prefs).apiKey)
    }

    @Test
    fun `redact never reveals the key`() {
        assertEquals("", ApiKeyStore.redact(null))
        assertEquals("", ApiKeyStore.redact(""))
        assertEquals("***", ApiKeyStore.redact("super-secret"))
        assertFalse(ApiKeyStore.redact("super-secret").contains("super"))
    }

    @Test
    fun `toString of the store does not contain the key`() {
        val store = ApiKeyStore.forTesting(MemoryPrefs())
        store.setApiKey("do-not-print")
        assertFalse(store.toString().contains("do-not-print"))
    }
}
