package com.sunlink.svitgrid.integration

import com.sunlink.svitgrid.data.dto.MeasurementValueDto
import com.sunlink.svitgrid.ui.redesign.isConfirmed
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.time.Instant

/** Stage 70 — фактичне відображення реальних даних, а не лише наявність DTO. */
class Stage70TelemetryDisplayTest {

    private fun item(carried: Boolean, timestamp: String?) = MeasurementValueDto(
        normalized_value = 163.0,
        unit = "W",
        confidence = "corroborated",
        quality = "valid",
        timestamp = timestamp,
        last_updated = timestamp,
        carried_over = carried
    )

    @Test
    fun `fresh carried over value is still confirmed`() {
        val now = Instant.now().minusSeconds(30).toString()
        assertTrue(isConfirmed(item(carried = true, timestamp = now), false))
        assertFalse(isConfirmed(item(carried = true, timestamp = now), true))
    }

    @Test
    fun `old carried over value is not presented as fresh`() {
        val old = Instant.now().minusSeconds(3600).toString()
        assertFalse(isConfirmed(item(carried = true, timestamp = old), false))
    }

    @Test
    fun `unknown timestamp of carried value is not confirmed`() {
        assertFalse(isConfirmed(item(carried = true, timestamp = null), false))
        assertTrue(isConfirmed(item(carried = false, timestamp = null), false))
    }

    @Test
    fun `solar screen shows total pv energy and keeps clean home background`() {
        val solar = File("src/main/java/com/sunlink/svitgrid/ui/redesign/SolarScreen.kt").readText()
        assertTrue(solar.contains("telemetryNumber(full, \"pv\", \"total_energy\")"))
        assertTrue(solar.contains("Всього:"))
        val home = File("src/main/java/com/sunlink/svitgrid/ui/redesign/HomeScreen.kt").readText()
        assertFalse(home.contains("house_reference"))
        assertFalse(home.contains("LottieAnimation"))
        assertFalse(home.contains("weatherRes("))
        assertTrue(home.contains("PremiumEnergyFlow("))
    }
}
