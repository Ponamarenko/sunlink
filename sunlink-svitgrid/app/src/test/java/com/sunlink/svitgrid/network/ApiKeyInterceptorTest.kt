package com.sunlink.svitgrid.network

import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.util.concurrent.atomic.AtomicReference

/**
 * Stage 84 — `X-API-Key` interceptor and 401/403 signalling.
 * Verified against a local MockWebServer, not production.
 */
class ApiKeyInterceptorTest {

    private lateinit var server: MockWebServer

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun client(key: AtomicReference<String>, interceptor: ApiKeyInterceptor) =
        OkHttpClient.Builder().addInterceptor(interceptor).build()

    @Test
    fun `adds X-API-Key header to protected requests`() {
        val key = AtomicReference("secret-key")
        val interceptor = ApiKeyInterceptor { key.get() }
        server.enqueue(MockResponse().setBody("{}"))
        client(key, interceptor).newCall(Request.Builder().url(server.url("/api/telemetry/full")).build()).execute().close()
        val recorded = server.takeRequest()
        assertEquals("secret-key", recorded.getHeader("X-API-Key"))
        assertFalse("key must never be in URL", recorded.path!!.contains("secret-key"))
    }

    @Test
    fun `open endpoints never receive the key`() {
        val interceptor = ApiKeyInterceptor { "secret-key" }
        server.enqueue(MockResponse().setBody("{}"))
        server.enqueue(MockResponse().setBody("{}"))
        val c = OkHttpClient.Builder().addInterceptor(interceptor).build()
        c.newCall(Request.Builder().url(server.url("/api/health")).build()).execute().close()
        c.newCall(Request.Builder().url(server.url("/api/version")).build()).execute().close()
        assertNull(server.takeRequest().getHeader("X-API-Key"))
        assertNull(server.takeRequest().getHeader("X-API-Key"))
    }

    @Test
    fun `empty key means no header - legacy compatibility`() {
        val interceptor = ApiKeyInterceptor { "" }
        server.enqueue(MockResponse().setBody("{}"))
        OkHttpClient.Builder().addInterceptor(interceptor).build()
            .newCall(Request.Builder().url(server.url("/api/telemetry/full")).build()).execute().close()
        assertNull(server.takeRequest().getHeader("X-API-Key"))
    }

    @Test
    fun `key change applies to the very next request without rebuilding client`() {
        val key = AtomicReference("first")
        val interceptor = ApiKeyInterceptor { key.get() }
        val c = OkHttpClient.Builder().addInterceptor(interceptor).build()
        server.enqueue(MockResponse().setBody("{}"))
        server.enqueue(MockResponse().setBody("{}"))
        server.enqueue(MockResponse().setBody("{}"))
        c.newCall(Request.Builder().url(server.url("/status")).build()).execute().close()
        key.set("second")
        c.newCall(Request.Builder().url(server.url("/status")).build()).execute().close()
        key.set("")
        c.newCall(Request.Builder().url(server.url("/status")).build()).execute().close()
        assertEquals("first", server.takeRequest().getHeader("X-API-Key"))
        assertEquals("second", server.takeRequest().getHeader("X-API-Key"))
        assertNull(server.takeRequest().getHeader("X-API-Key"))
    }

    @Test
    fun `401 and 403 are reported once and can be reset`() {
        val interceptor = ApiKeyInterceptor { "bad" }
        val c = OkHttpClient.Builder().addInterceptor(interceptor).build()
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail":"Invalid or missing API key"}"""))
        server.enqueue(MockResponse().setResponseCode(403).setBody("{}"))
        server.enqueue(MockResponse().setBody("{}"))
        c.newCall(Request.Builder().url(server.url("/api/telemetry/full")).build()).execute().close()
        c.newCall(Request.Builder().url(server.url("/api/telemetry/full")).build()).execute().close()
        assertTrue(interceptor.consumeAuthFailure())
        assertFalse("consumed flag is cleared", interceptor.consumeAuthFailure())
        c.newCall(Request.Builder().url(server.url("/api/telemetry/full")).build()).execute().close()
        assertFalse("200 does not set the flag", interceptor.consumeAuthFailure())
        interceptor.resetAuthFailures()
        assertFalse(interceptor.consumeAuthFailure())
    }

    @Test
    fun `isOpenPath matches only public endpoints`() {
        assertTrue(ApiKeyInterceptor.isOpenPath("/api/health"))
        assertTrue(ApiKeyInterceptor.isOpenPath("/api/version"))
        assertTrue(ApiKeyInterceptor.isOpenPath("/"))
        assertFalse(ApiKeyInterceptor.isOpenPath("/api/telemetry/full"))
        assertFalse(ApiKeyInterceptor.isOpenPath("/api/history/series"))
        assertFalse(ApiKeyInterceptor.isOpenPath("/status"))
    }
}
