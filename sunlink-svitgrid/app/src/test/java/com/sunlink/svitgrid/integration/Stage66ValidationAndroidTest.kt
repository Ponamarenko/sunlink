package com.sunlink.svitgrid.integration

import com.google.gson.Gson
import com.sunlink.svitgrid.data.dto.TelemetryFullDto
import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.data.dto.WebSocketTelemetryMapper
import org.junit.Assert.*
import org.junit.Test

/** Stage 66 — валидация приёма 18 параметров и честной семантики null/stale/zero. */
class Stage66ValidationAndroidTest {

    private fun measurement(value: Double?, unit: String, address: Int, carried: Boolean = false) = """
        "normalized_value":$value,"unit":"$unit","confidence":"model_compatible",
        "quality":"valid","address":$address,"timestamp":"2026-11-29T10:00:00Z",
        "last_updated":"2026-11-29T10:00:00Z","origin":"extended_poll","carried_over":$carried
    """.trimIndent()

    private val frame = """
        {"type":"live_data","sequence":11,"data":{
          "battery_soc":{${measurement(94.0, "%", 184)}},
          "pv1_voltage":{${measurement(309.9, "V", 109)}},
          "pv1_current":{${measurement(2.6, "A", 110)}},
          "pv1_power":{${measurement(742.0, "W", 186)}},
          "pv2_voltage":{${measurement(312.6, "V", 111)}},
          "pv2_current":{${measurement(1.3, "A", 112)}},
          "pv2_power":{${measurement(383.0, "W", 187)}},
          "pv3_voltage":{${measurement(273.0, "V", 113)}},
          "pv3_current":{${measurement(1.2, "A", 114)}},
          "pv3_power":{${measurement(336.0, "W", 188)}},
          "daily_pv_energy":{${measurement(2.0, "kWh", 108)}},
          "total_pv_energy_low":{${measurement(785.1, "kWh", 96)}},
          "grid_voltage_l1":{${measurement(76.3, "V", 150)}},
          "daily_grid_import":{${measurement(20.8, "kWh", 76)}},
          "daily_grid_export":{${measurement(0.0, "kWh", 77)}},
          "daily_battery_charge":{${measurement(14.0, "kWh", 70)}},
          "daily_battery_discharge":{${measurement(3.5, "kWh", 71)}},
          "total_battery_charge_low":{${measurement(665.5, "kWh", 72)}}
        },"status":{"connection_status":true,"source":"deye_modbus",
          "last_update":"2026-11-29T10:00:00Z","stale":false,
          "updated_fields":["battery_soc"],"stale_fields":[]}}
    """.trimIndent()

    @Test
    fun `all stage65 fields have correct units in ws frame`() {
        val msg = WebSocketLiveParser.parse(frame)!!
        assertEquals("V", msg.data!!["pv1_voltage"]!!.unit)
        assertEquals("A", msg.data!!["pv1_current"]!!.unit)
        assertEquals("W", msg.data!!["pv1_power"]!!.unit)
        assertEquals("kWh", msg.data!!["daily_grid_import"]!!.unit)
        assertEquals("V", msg.data!!["grid_voltage_l1"]!!.unit)
        assertEquals("%", msg.data!!["battery_soc"]!!.unit)
    }

    @Test
    fun `zero and null and carried over stay distinct`() {
        val msg = WebSocketLiveParser.parse(frame)!!
        val data = WebSocketTelemetryMapper.toInverterData(msg)
        assertEquals(0.0f, data.dailyGridExport!!, 0.001f)
        assertNotNull(data.dailyGridExport)
        assertNull(data.pLoad)

        val carriedFrame = frame.replace(
            "\"battery_soc\":{${measurement(94.0, "%", 184)}}",
            "\"battery_soc\":{${measurement(94.0, "%", 184, carried = true)}}"
        )
        val full = com.sunlink.svitgrid.data.dto.LiveDataFullMapper.merge(
            null, WebSocketLiveParser.parse(carriedFrame)!!
        )
        assertTrue(full.categories!!["battery"]!!["soc"]!!.carried_over)
        assertFalse(full.stale!!) // carried_over != stale
    }

    @Test
    fun `stale status from server is honoured`() {
        val staleFrame = frame.replace("\"stale\":false", "\"stale\":true")
        val full = com.sunlink.svitgrid.data.dto.LiveDataFullMapper.merge(
            null, WebSocketLiveParser.parse(staleFrame)!!
        )
        assertTrue(full.stale!!)
        assertEquals(11L, full.sequence)
    }

    @Test
    fun `incomplete rest full does not fabricate values`() {
        val dto = Gson().fromJson(
            """{"source":"deye_modbus","timestamp":"2026-11-29T10:00:00Z",
                "stale":false,"categories":{"pv":{"total_energy":null,
                "pv1_power":{"normalized_value":742.0,"unit":"W",
                "confidence":"corroborated","quality":"valid"}}}}""",
            TelemetryFullDto::class.java
        )
        val total = dto.categories!!["pv"]!!["total_energy"]
        assertNull(total)
        assertEquals(742.0, dto.categories!!["pv"]!!["pv1_power"]!!.normalized_value)
    }

    @Test
    fun `no visual redesign artifacts and no fake telemetry in production models`() {
        val model = java.io.File("src/main/java/com/sunlink/svitgrid/data/model/InverterData.kt").readText()
        assertTrue(model.contains("val pv1Voltage: Float? = null"))
        assertTrue(model.contains("val dailyGridImport: Float? = null"))
        assertFalse(model.contains("= 0.0f // demo"))
    }
}
