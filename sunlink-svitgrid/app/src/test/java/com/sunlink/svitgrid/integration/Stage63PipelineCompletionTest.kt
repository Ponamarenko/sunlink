package com.sunlink.svitgrid.integration

import com.google.gson.Gson
import com.sunlink.svitgrid.data.dto.LiveDataFullMapper
import com.sunlink.svitgrid.data.dto.TelemetryFullDto
import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.data.dto.WebSocketTelemetryMapper
import com.sunlink.svitgrid.data.model.InverterUiState
import com.sunlink.svitgrid.data.repository.DataRepository
import com.sunlink.svitgrid.viewmodel.MainViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.io.File

/**
 * Stage 63 — регрессионные тесты потерь REST/WS и пер-полевой свежести.
 * Только локальные JSON-фикстуры и mock-сервер, без физического инвертора.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class Stage63PipelineCompletionTest {
    private val dispatcher = UnconfinedTestDispatcher()

    @Before fun setUp() { Dispatchers.setMain(dispatcher) }
    @After fun tearDown() { Dispatchers.resetMain() }

    private val wsFrame = """
        {
          "type":"live_data","sequence":42,
          "data":{
            "battery_soc":{"normalized_value":94.0,"raw_value":94,"unit":"%",
              "confidence":"corroborated","quality":"valid","address":184,
              "timestamp":"2026-11-29T10:00:00Z","last_updated":"2026-11-29T10:00:00Z",
              "origin":"active_poll","carried_over":false},
            "pv1_power":{"normalized_value":100.0,"unit":"W","confidence":"calculated",
              "quality":"valid","address":186,"timestamp":"2026-11-29T10:00:00Z",
              "last_updated":"2026-11-29T10:00:00Z","origin":"calculated","carried_over":false},
            "pv2_power":{"normalized_value":200.0,"unit":"W","confidence":"calculated",
              "quality":"valid","address":187,"timestamp":"2026-11-29T10:00:00Z",
              "last_updated":"2026-11-29T10:00:00Z","origin":"calculated","carried_over":false},
            "pv3_power":{"normalized_value":300.0,"unit":"W","confidence":"calculated",
              "quality":"valid","address":188,"timestamp":"2026-11-29T10:00:00Z",
              "last_updated":"2026-11-29T10:00:00Z","origin":"calculated","carried_over":false},
            "pv_total_power":{"normalized_value":600.0,"unit":"W","confidence":"calculated",
              "quality":"valid","timestamp":"2026-11-29T10:00:00Z",
              "last_updated":"2026-11-29T10:00:00Z","origin":"calculated","carried_over":false},
            "total_pv_energy_low":{"normalized_value":785.1,"unit":"kWh",
              "confidence":"model_compatible","quality":"valid","address":96,
              "timestamp":"2026-11-29T10:00:00Z","last_updated":"2026-11-29T10:00:00Z",
              "origin":"extended_poll","carried_over":false},
            "grid_power":{"normalized_value":-250.0,"unit":"W","confidence":"model_compatible",
              "quality":"valid","timestamp":"2026-11-29T10:00:00Z","carried_over":false},
            "load_power":{"normalized_value":850.0,"unit":"W","confidence":"model_compatible",
              "quality":"valid","timestamp":"2026-11-29T10:00:00Z","carried_over":false},
            "battery_temperature":{"normalized_value":24.0,"unit":"°C",
              "confidence":"model_compatible","quality":"valid",
              "timestamp":"2026-11-20T10:00:00Z","last_updated":"2026-11-20T10:00:00Z",
              "origin":"extended_poll","carried_over":true}
          },
          "status":{"connection_status":true,"last_update":"2026-11-29T10:00:00Z",
            "inverter_id":"deye_sg02lp1_am3","source":"deye_modbus","stale":false,
            "updated_fields":["battery_soc","pv_total_power","grid_power","load_power"],
            "stale_fields":["battery_temperature"]},
          "timestamp":"2026-11-29T10:00:00Z"
        }
    """.trimIndent()

    @Test
    fun `ws frame fills previously lost flat fields`() {
        val message = WebSocketLiveParser.parse(wsFrame)!!
        val data = WebSocketTelemetryMapper.toInverterData(message)
        assertEquals(600.0f, data.pSun!!, 0.001f)
        assertEquals(-250.0f, data.pGrid!!, 0.001f)
        assertEquals(850.0f, data.pLoad!!, 0.001f)
        assertEquals(785.1f, data.totalPvEnergy!!, 0.001f)
        assertEquals(94.0f, data.batterySoc!!, 0.001f)
    }

    @Test
    fun `ws merge keeps per field provenance and never retimes carried values`() {
        val merged = LiveDataFullMapper.merge(null, WebSocketLiveParser.parse(wsFrame)!!)
        val battery = merged.categories!!["battery"]!!["soc"]!!
        assertEquals("active_poll", battery.origin)
        assertFalse(battery.carried_over)
        assertEquals("2026-11-29T10:00:00Z", battery.last_updated)

        val temperature = merged.categories!!["battery"]!!["temperature"]!!
        assertTrue(temperature.carried_over)
        assertEquals("2026-11-20T10:00:00Z", temperature.timestamp)
        assertEquals("2026-11-20T10:00:00Z", temperature.last_updated)
        assertFalse(merged.stale!!)
        assertEquals(42L, merged.sequence)
    }

    @Test
    fun `incomplete ws frame does not overwrite rest fields`() {
        val current = Gson().fromJson(
            """{"source":"deye_modbus","timestamp":"2026-11-29T09:00:00Z",
                "categories":{"grid":{"voltage_l1":{"normalized_value":230.0,
                "unit":"V","confidence":"corroborated","quality":"valid",
                "timestamp":"2026-11-29T09:00:00Z"}}}}""",
            TelemetryFullDto::class.java
        )
        val partial = """
            {"type":"live_data","data":{"battery_soc":{"normalized_value":94.0,
              "unit":"%","quality":"valid"}},"status":{"connection_status":true,
              "last_update":"2026-11-29T10:00:00Z","source":"deye_modbus"}}
        """.trimIndent()
        val merged = LiveDataFullMapper.merge(current, WebSocketLiveParser.parse(partial)!!)
        assertEquals(230.0, merged.categories!!["grid"]!!["voltage_l1"]!!.normalized_value)
        assertEquals(94.0, merged.categories!!["battery"]!!["soc"]!!.normalized_value)
        assertNull(merged.categories!!["grid"]!!["power"])
    }

    @Test
    fun `null zero and carried over are distinct`() {
        val message = WebSocketLiveParser.parse(
            wsFrame.replace(
                "\"grid_power\":{\"normalized_value\":-250.0",
                "\"grid_power\":{\"normalized_value\":0.0"
            )
        )!!
        val data = WebSocketTelemetryMapper.toInverterData(message)
        assertEquals(0.0f, data.pGrid!!, 0.001f)
        assertNotNull(data.pGrid)
        val full = LiveDataFullMapper.merge(null, WebSocketLiveParser.parse(wsFrame)!!)
        assertNull(full.categories!!["grid"]!!["connected"])
        assertTrue(full.categories!!["battery"]!!["temperature"]!!.carried_over)
    }

    @Test
    fun `viewmodel receives pv total power from ws`() {
        val vm = MainViewModel(DataRepository(null))
        vm.onLiveDataMessage(WebSocketLiveParser.parse(wsFrame)!!)
        val state = vm.uiState.value as InverterUiState.Success
        assertEquals(600.0f, state.data.pSun!!, 0.001f)
        assertEquals(600.0, vm.fullTelemetry.value!!.categories!!["pv"]!!["total_power"]!!.normalized_value)
        assertEquals(42L, vm.fullTelemetry.value!!.sequence)
    }

    @Test
    fun `flat rest dto accepts real grid power and pv total`() {
        val server = MockWebServer()
        server.start()
        try {
            val retrofit = Retrofit.Builder()
                .baseUrl(server.url("/").toString())
                .addConverterFactory(GsonConverterFactory.create(Gson()))
                .build()
            val repository = DataRepository(retrofit.create(com.sunlink.svitgrid.network.ApiService::class.java))
            server.enqueue(MockResponse().setResponseCode(200).setBody("""
                {"grid_power":-250.0,"pv_total_power":600.0,"load_power":850.0,
                 "batt_soc":94.0,"connection_status":true,"source":"deye_modbus",
                 "timestamp":"2026-11-29T10:00:00Z"}
            """.trimIndent()).addHeader("Content-Type", "application/json"))
            kotlinx.coroutines.runBlocking {
                val result = repository.loadInverterData() as com.sunlink.svitgrid.data.model.Result.Success
                assertEquals(-250.0f, result.data.first.pGrid!!, 0.001f)
                assertEquals(600.0f, result.data.first.pSun!!, 0.001f)
                assertEquals(850.0f, result.data.first.pLoad!!, 0.001f)
            }
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `source guards hold`() {
        val repository = File("src/main/java/com/sunlink/svitgrid/data/repository/DataRepository.kt").readText()
        assertTrue(repository.contains("dto.grid_power"))
        assertTrue(repository.contains("dto.pv_total_power"))
        val helper = File("src/main/java/com/sunlink/svitgrid/ui/redesign/TelemetryHelpers.kt").readText()
        assertTrue(helper.contains("item.carried_over"))
    }
}
