package com.sunlink.svitgrid.network

import com.sunlink.svitgrid.data.ApiKeyStore
import java.util.concurrent.atomic.AtomicInteger
import okhttp3.Interceptor
import okhttp3.Response

/**
 * Stage 84 — adds `X-API-Key` to protected backend requests.
 *
 * The key is read from [ApiKeyStore] on every call (in-memory, no disk I/O) so
 * changing or clearing it in Settings takes effect on the very next request
 * without rebuilding the OkHttp client. Open endpoints (`/api/health`,
 * `/api/version`, `/`) never receive the header, so a wrong key cannot break
 * diagnostics. The key is never logged: [HttpLoggingInterceptor] redacts it.
 */
class ApiKeyInterceptor(private val keyProvider: () -> String) : Interceptor {

    /** Count of 401/403 responses seen since the last [resetAuthFailures]. */
    private val authFailures = AtomicInteger(0)

    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        val path = request.url.encodedPath
        val key = keyProvider()
        val outgoing = if (key.isEmpty() || isOpenPath(path)) request
        else request.newBuilder().header(HEADER, key).build()
        val response = chain.proceed(outgoing)
        if (response.code == 401 || response.code == 403) authFailures.incrementAndGet()
        return response
    }

    /** True once after a 401/403 was observed; cleared by [resetAuthFailures]. */
    fun consumeAuthFailure(): Boolean = authFailures.getAndSet(0) > 0

    fun resetAuthFailures() {
        authFailures.set(0)
    }

    /** Test hook: simulate a 401/403 without a real HTTP exchange. */
    internal fun markAuthFailureForTesting() {
        authFailures.incrementAndGet()
    }

    companion object {
        const val HEADER = "X-API-Key"
        private val OPEN_PATHS = setOf("/", "/api/health", "/api/version")

        fun isOpenPath(path: String): Boolean = path in OPEN_PATHS
    }
}
