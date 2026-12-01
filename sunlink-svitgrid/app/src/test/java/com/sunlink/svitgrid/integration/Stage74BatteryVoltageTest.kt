package com.sunlink.svitgrid.integration

import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.data.dto.WebSocketTelemetryMapper
import org.junit.Assert.*
import org.junit.Test

/** Stage 74 — battery voltage (183) доходить до існуючих Android-моделей. */
class Stage74BatteryVoltageTest {

    private fun frame(value: String, quality: String = "valid") = """
        {"type":"live_data","data":{"battery_soc":{"normalized_value":94.0,
          "unit":"%","quality":"valid"},
          "battery_voltage":{"normalized_value":$value,"unit":"V",
          "confidence":"physically_verified","quality":"$quality","address":183,
          "timestamp":"2026-12-01T05:00:00Z","last_updated":"2026-12-01T05:00:00Z",
          "origin":"extended_poll","carried_over":false}},
         "status":{"connection_status":true,"source":"deye_modbus",
          "last_update":"2026-12-01T05:00:00Z","stale":false}}
    """.trimIndent()

    @Test
    fun `confirmed battery voltage reaches domain model`() {
        val data = WebSocketTelemetryMapper.toInverterData(WebSocketLiveParser.parse(frame("53.22"))!!)
        assertEquals(53.22f, data.batteryVoltage!!, 0.001f)
        assertEquals(94.0f, data.batterySoc!!, 0.001f)
    }

    @Test
    fun `real zero and null are distinct from missing value`() {
        val zero = WebSocketTelemetryMapper.toInverterData(WebSocketLiveParser.parse(frame("0.0"))!!)
        assertNotNull(zero.batteryVoltage)
        assertEquals(0.0f, zero.batteryVoltage!!, 0.001f)

        val unavailable = WebSocketTelemetryMapper.toInverterData(
            WebSocketLiveParser.parse(frame("null", quality = "unavailable"))!!
        )
        assertNull(unavailable.batteryVoltage)
    }
}
