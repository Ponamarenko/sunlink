package com.sunlink.svitgrid.data.dto

import java.time.Instant
import java.time.OffsetDateTime

/**
 * Единая оценка возраста телеметрии для REST и WebSocket.
 *
 *Backend передаёт ISO-время (Z, +00:00 или другой offset). Неразбираемое
 *время НЕ объявляется застаревшим: мы не должны выдумывать состояние,
 *которого сервер не подтвердил.
 */
object TelemetryFreshness {
    const val STALE_THRESHOLD_MS = 60_000L

    fun instantOf(timestamp: String?): Instant? {
        if (timestamp.isNullOrBlank()) return null
        return try {
            OffsetDateTime.parse(timestamp).toInstant()
        } catch (e: Exception) {
            try {
                Instant.parse(timestamp)
            } catch (e2: Exception) {
                null
            }
        }
    }

    fun isStale(timestamp: String?): Boolean {
        val instant = instantOf(timestamp) ?: return false
        val age = System.currentTimeMillis() - instant.toEpochMilli()
        return age > STALE_THRESHOLD_MS
    }
}
