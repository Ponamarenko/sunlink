package com.sunlink.svitgrid.data

/**
 * Thin logging facade.
 *
 * `android.util.Log` is a native stub in plain JVM unit tests and throws
 * `UnsatisfiedLinkError`, which used to kill error-path coroutines before the
 * UI state was updated. Routing ViewModel warnings through this facade keeps
 * error handling testable without changing runtime behaviour on device.
 */
object AppLog {
    @Volatile var sink: (level: Char, tag: String, message: String, error: Throwable?) -> Unit = androidSink()

    fun w(tag: String, message: String, error: Throwable? = null) = safe('W', tag, message, error)
    fun e(tag: String, message: String, error: Throwable? = null) = safe('E', tag, message, error)

    private fun safe(level: Char, tag: String, message: String, error: Throwable?) {
        try {
            sink(level, tag, message, error)
        } catch (_: Throwable) {
            // Logging must never break the caller (JVM tests, broken devices).
        }
    }

    private fun androidSink(): (Char, String, String, Throwable?) -> Unit = { level, tag, message, error ->
        when (level) {
            'E' -> if (error != null) android.util.Log.e(tag, message, error) else android.util.Log.e(tag, message)
            else -> if (error != null) android.util.Log.w(tag, message, error) else android.util.Log.w(tag, message)
        }
    }
}
