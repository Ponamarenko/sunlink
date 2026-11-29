package com.sunlink.svitgrid.integration

import com.google.gson.Gson
import com.sunlink.svitgrid.data.dto.LiveDataFullMapper
import com.sunlink.svitgrid.data.dto.TelemetryFullDto
import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.data.map.WsToFullFieldMap
import org.junit.Assert.*
import org.junit.Test
import java.io.File

/**
 * Stage 60 — функциональная полнота: REST/WS-контракт и его покрытие Android.
 * Тест использует только реальные имена параметров из /api/telemetry/catalog.
 */
class Stage60FunctionalCompletenessTest {

    /** 23 production_allowed параметра каталога (прочитано с production 2026-11-29). */
    private val productionAllowed = listOf(
        "daily_battery_charge", "daily_battery_discharge",
        "total_battery_charge_low", "total_battery_discharge_low",
        "daily_grid_import", "daily_grid_export",
        "total_pv_energy_low", "daily_pv_energy",
        "pv1_voltage", "pv1_current", "pv2_voltage", "pv2_current",
        "pv3_voltage", "pv3_current",
        "grid_voltage_l1", "load_power", "battery_voltage", "battery_soc",
        "pv1_power", "pv2_power", "pv3_power", "battery_current", "grid_frequency"
    )

    private fun frame(data: String, timestamp: String = "2026-11-29T10:00:00Z") = """
        {"type":"live_data","data":{$data},
         "status":{"connection_status":true,"last_update":"$timestamp",
                   "inverter_id":"deye_sg02lp1_am3","source":"deye_modbus"},
         "timestamp":"$timestamp"}
    """.trimIndent()

    private fun measurement(value: Double) = """
        "raw_value":1,"normalized_value":$value,"unit":"X","confidence":"model_compatible",
        "quality":"valid","address":1,"timestamp":"2026-11-29T10:00:00Z","verification":null
    """.trimIndent()

    @Test
    fun `every production allowed catalog parameter has a full model target`() {
        productionAllowed.forEach { parameter ->
            assertTrue("No full-model target for $parameter", WsToFullFieldMap.targets(parameter).isNotEmpty())
        }
    }

    @Test
    fun `ws keys use catalog names not legacy aliases`() {
        val message = WebSocketLiveParser.parse(
            frame(
                listOf(
                    "\"total_pv_energy_low\":{${measurement(785.1)}}",
                    "\"daily_grid_import\":{${measurement(20.8)}}",
                    "\"daily_grid_export\":{${measurement(0.0)}}",
                    "\"total_battery_charge_low\":{${measurement(665.5)}}",
                    "\"battery_status\":{${measurement(0.0)}}",
                    "\"unknown_parameter\":{${measurement(1.0)}}"
                ).joinToString(",")
            )
        )!!
        val merged = LiveDataFullMapper.merge(null, message)
        val categories = merged.categories!!

        assertEquals(785.1, categories["pv"]!!["total_energy"]!!.normalized_value)
        assertEquals(785.1, categories["energy"]!!["total_generation"]!!.normalized_value)
        assertEquals(20.8, categories["grid"]!!["import_energy"]!!.normalized_value)
        assertEquals(20.8, categories["energy"]!!["daily_grid_import"]!!.normalized_value)
        assertEquals(0.0, categories["grid"]!!["export_energy"]!!.normalized_value)
        assertEquals(665.5, categories["battery"]!!["total_charge_energy"]!!.normalized_value)
        assertEquals(0.0, categories["status"]!!["battery"]!!.normalized_value)
        assertFalse(categories.values.any { it.containsKey("unknown_parameter") })
    }

    @Test
    fun `ws merge recomputes stale and keeps inverter id`() {
        val now = java.time.Instant.now()
        val fresh = WebSocketLiveParser.parse(
            frame("\"battery_soc\":{${measurement(94.0)}}", now.toString())
        )!!
        val old = WebSocketLiveParser.parse(
            frame("\"battery_soc\":{${measurement(94.0)}}", now.minusSeconds(86400).toString())
        )!!

        val freshMerged = LiveDataFullMapper.merge(
            TelemetryFullDto(stale = true), fresh
        )
        val oldMerged = LiveDataFullMapper.merge(
            TelemetryFullDto(stale = false), old
        )

        assertFalse(freshMerged.stale!!)
        assertTrue(oldMerged.stale!!)
        assertEquals("deye_sg02lp1_am3", freshMerged.inverter_id)
    }

    @Test
    fun `unparseable timestamp does not invent stale state`() {
        val message = WebSocketLiveParser.parse(
            frame("\"battery_soc\":{${measurement(94.0)}}", "t")
        )!!
        val merged = LiveDataFullMapper.merge(TelemetryFullDto(stale = true), message)
        assertTrue(merged.stale!!)
    }

    @Test
    fun `missing measurements stay null instead of zero`() {
        val message = WebSocketLiveParser.parse(
            frame("\"battery_soc\":{\"normalized_value\":null,\"quality\":\"unavailable\"}")
        )!!
        val merged = LiveDataFullMapper.merge(null, message)
        assertNull(merged.categories!!["battery"]!!["soc"]!!.normalized_value)
    }

    @Test
    fun `redesign screens read real full model keys`() {
        val directory = File("src/main/java/com/sunlink/svitgrid/ui/redesign")
        val sources = directory.listFiles { file -> file.extension == "kt" }
            ?.associate { it.name to it.readText() }
            ?: emptyMap()
        assertTrue(sources.isNotEmpty())

        listOf("HomeScreen.kt", "EnergyScreen.kt", "LoadScreen.kt", "AnalyticsScreen.kt").forEach { name ->
            val source = sources[name] ?: throw AssertionError("Missing $name")
            assertFalse("$name still reads dead load.daily_energy", source.contains("\"load\", \"daily_energy\""))
            assertFalse("$name still reads dead grid daily keys",
                source.contains("daily_import_energy") || source.contains("daily_export_energy"))
        }
        assertFalse("365d is not a backend period", sources["AnalyticsScreen.kt"]!!.contains("365d"))
    }

    @Test
    fun `flat rest mapper keeps real inverter id and load power`() {
        val source = File("src/main/java/com/sunlink/svitgrid/data/repository/DataRepository.kt").readText()
        assertTrue(source.contains("inverterId = dto.inverter_id"))
        assertTrue(source.contains("dto.load_power"))
        val dto = Gson().fromJson(
            """{"inverter_id":"deye_sg02lp1_am3","load_power":3656.0,"p_load":null}""",
            com.sunlink.svitgrid.data.dto.LiveRawDto::class.java
        )
        assertEquals(3656.0, dto.load_power!!, 0.0)
        assertNull(dto.p_load)
    }
}
