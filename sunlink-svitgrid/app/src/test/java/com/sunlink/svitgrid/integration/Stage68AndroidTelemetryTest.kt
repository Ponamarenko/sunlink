package com.sunlink.svitgrid.integration

import com.sunlink.svitgrid.data.dto.LiveDataFullMapper
import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.data.dto.WebSocketTelemetryMapper
import com.sunlink.svitgrid.data.model.InverterUiState
import com.sunlink.svitgrid.data.repository.DataRepository
import com.sunlink.svitgrid.ui.redesign.isUnverifiedGridVoltage
import com.sunlink.svitgrid.viewmodel.MainViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.io.File

/** Stage 68 — підключення реальної телеметрії Stage 67 до існуючих екранів. */
@OptIn(ExperimentalCoroutinesApi::class)
class Stage68AndroidTelemetryTest {
    private val dispatcher = UnconfinedTestDispatcher()

    @Before fun setUp() { Dispatchers.setMain(dispatcher) }
    @After fun tearDown() { Dispatchers.resetMain() }

    private fun m(value: Double?, address: Int, unit: String, carried: Boolean = false) = """
        "normalized_value":$value,"raw_value":0,"unit":"$unit","confidence":"model_compatible",
        "quality":"valid","address":$address,"timestamp":"2026-11-30T06:23:31Z",
        "last_updated":"2026-11-30T06:23:31Z","origin":"extended_poll","carried_over":$carried
    """.trimIndent()

    private val productionFrame = """
        {"type":"live_data","sequence":8,"data":{
          "battery_soc":{${m(96.0, 184, "%")}},
          "battery_voltage":{${m(53.07, 183, "V")}},
          "pv1_voltage":{${m(292.6, 109, "V")}},
          "pv1_current":{${m(0.5, 110, "A")}},
          "pv1_power":{${m(163.0, 186, "W")}},
          "pv2_voltage":{${m(304.8, 111, "V")}},
          "pv2_current":{${m(0.3, 112, "A")}},
          "pv2_power":{${m(94.0, 187, "W")}},
          "pv3_voltage":{${m(261.9, 113, "V")}},
          "pv3_current":{${m(0.2, 114, "A")}},
          "pv3_power":{${m(77.0, 188, "W")}},
          "pv_total_power":{${m(334.0, 0, "W")}},
          "daily_pv_energy":{${m(0.2, 108, "kWh")}},
          "total_pv_energy_low":{${m(792.2, 96, "kWh")}},
          "grid_voltage_l1":{${m(75.8, 150, "V")}},
          "daily_grid_import":{${m(20.4, 76, "kWh")}},
          "daily_grid_export":{${m(0.0, 77, "kWh")}},
          "daily_battery_charge":{${m(12.3, 70, "kWh")}},
          "daily_battery_discharge":{${m(2.2, 71, "kWh")}}
        },"status":{"connection_status":true,"source":"deye_modbus",
          "last_update":"2026-11-30T06:24:02Z","stale":false,
          "updated_fields":["battery_soc","grid_voltage_l1"],
          "stale_fields":["pv1_voltage","daily_grid_import"]}}
    """.trimIndent()

    @Test
    fun `real production values reach viewmodel and domain model`() {
        val vm = MainViewModel(DataRepository(null))
        vm.onLiveDataMessage(WebSocketLiveParser.parse(productionFrame)!!)
        val state = vm.uiState.value as InverterUiState.Success
        assertEquals(96.0f, state.data.batterySoc!!, 0.001f)
        assertEquals(334.0f, state.data.pSun!!, 0.001f)
        assertEquals(163.0f, state.data.pv1Power!!, 0.001f)
        assertEquals(20.4f, state.data.dailyGridImport!!, 0.001f)
        assertEquals(0.0f, state.data.dailyGridExport!!, 0.001f)
        val full = vm.fullTelemetry.value!!
        assertEquals(292.6, full.categories!!["pv"]!!["pv1_voltage"]!!.normalized_value)
        assertEquals(20.4, full.categories!!["grid"]!!["import_energy"]!!.normalized_value)
        assertNull(full.categories!!["grid"]!!["power"])
        assertEquals(8L, full.sequence)
    }

    @Test
    fun `grid voltage is explicitly unverified`() {
        assertTrue(isUnverifiedGridVoltage("grid", "voltage_l1"))
        assertFalse(isUnverifiedGridVoltage("grid", "power"))
        assertFalse(isUnverifiedGridVoltage("pv", "voltage_l1"))
        val gridSource = File("src/main/java/com/sunlink/svitgrid/ui/redesign/GridScreen.kt").readText()
        assertTrue(gridSource.contains("Перевіряється"))
        assertFalse(gridSource.contains("val gridFields = listOf(\"power\", \"voltage_l1\""))
        val allSource = File("src/main/java/com/sunlink/svitgrid/ui/redesign/AllParametersScreen.kt").readText()
        assertTrue(allSource.contains("isUnverifiedGridVoltage"))
    }

    @Test
    fun `carried over and stale are distinct from fresh and null`() {
        val merged = LiveDataFullMapper.merge(null, WebSocketLiveParser.parse(productionFrame)!!)
        val pvVoltage = merged.categories!!["pv"]!!["pv1_voltage"]!!
        assertTrue(pvVoltage.carried_over)
        assertFalse(merged.stale!!)
        val soc = merged.categories!!["battery"]!!["soc"]!!
        assertFalse(soc.carried_over)
        assertEquals("extended_poll", soc.origin)

        val staleFrame = productionFrame.replace("\"stale\":false", "\"stale\":true")
        assertTrue(LiveDataFullMapper.merge(null, WebSocketLiveParser.parse(staleFrame)!!).stale!!)
        assertNull(merged.categories!!["load"]?.get("power"))
    }

    @Test
    fun `units match production contract`() {
        val data = WebSocketTelemetryMapper.toInverterData(WebSocketLiveParser.parse(productionFrame)!!)
        assertNotNull(data.pv1Voltage)
        assertNotNull(data.pv1Current)
        assertNotNull(data.pv1Power)
        assertNotNull(data.dailyGridImport)
        assertNotNull(data.dailyGridExport)
        assertNotNull(data.batterySoc)
        val frame = WebSocketLiveParser.parse(productionFrame)!!
        assertEquals("V", frame.data!!["pv1_voltage"]!!.unit)
        assertEquals("A", frame.data!!["pv1_current"]!!.unit)
        assertEquals("W", frame.data!!["pv1_power"]!!.unit)
        assertEquals("kWh", frame.data!!["daily_grid_import"]!!.unit)
    }

    @Test
    fun `partial ws frame does not erase rest state`() {
        val current = LiveDataFullMapper.merge(null, WebSocketLiveParser.parse(productionFrame)!!)
        val partial = """
            {"type":"live_data","data":{"battery_soc":{${m(97.0, 184, "%")}}},
             "status":{"connection_status":true,"source":"deye_modbus",
             "last_update":"2026-11-30T06:25:00Z","stale":false}}
        """.trimIndent()
        val merged = LiveDataFullMapper.merge(current, WebSocketLiveParser.parse(partial)!!)
        assertEquals(97.0, merged.categories!!["battery"]!!["soc"]!!.normalized_value)
        assertEquals(163.0, merged.categories!!["pv"]!!["pv1_power"]!!.normalized_value)
        assertEquals(20.4, merged.categories!!["grid"]!!["import_energy"]!!.normalized_value)
    }
}
