package com.sunlink.svitgrid.integration

import com.google.gson.Gson
import com.sunlink.svitgrid.data.dto.LiveDataFullMapper
import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.data.dto.WebSocketTelemetryMapper
import com.sunlink.svitgrid.data.model.InverterUiState
import com.sunlink.svitgrid.data.model.Result
import com.sunlink.svitgrid.data.repository.DataRepository
import com.sunlink.svitgrid.network.ApiService
import com.sunlink.svitgrid.viewmodel.MainViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.runBlocking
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

/** Stage 65 — конец цепочки подтверждённых read-only групп в Android. */
@OptIn(ExperimentalCoroutinesApi::class)
class Stage65TelemetryActivationTest {
    private val dispatcher = UnconfinedTestDispatcher()

    @Before fun setUp() { Dispatchers.setMain(dispatcher) }
    @After fun tearDown() { Dispatchers.resetMain() }

    private fun wsValue(value: Double, unit: String, address: Int) = """
        "normalized_value":$value,"unit":"$unit","confidence":"model_compatible",
        "quality":"valid","address":$address,"timestamp":"2026-11-29T10:00:00Z",
        "last_updated":"2026-11-29T10:00:00Z","origin":"extended_poll","carried_over":false
    """.trimIndent()

    private val wsFrame = """
        {"type":"live_data","sequence":7,"data":{
          "battery_soc":{${wsValue(94.0, "%", 184)}},
          "pv1_voltage":{${wsValue(309.9, "V", 109)}},
          "pv1_current":{${wsValue(2.6, "A", 110)}},
          "pv1_power":{${wsValue(742.0, "W", 186)}},
          "pv2_power":{${wsValue(383.0, "W", 187)}},
          "pv3_power":{${wsValue(336.0, "W", 188)}},
          "pv_total_power":{${wsValue(1461.0, "W", 0)}},
          "daily_pv_energy":{${wsValue(2.0, "kWh", 108)}},
          "total_pv_energy_low":{${wsValue(785.1, "kWh", 96)}},
          "grid_voltage_l1":{${wsValue(76.3, "V", 150)}},
          "daily_grid_import":{${wsValue(20.8, "kWh", 76)}},
          "daily_grid_export":{${wsValue(0.0, "kWh", 77)}},
          "daily_battery_charge":{${wsValue(14.0, "kWh", 70)}}
        },"status":{"connection_status":true,"source":"deye_modbus",
          "last_update":"2026-11-29T10:00:00Z","stale":false,
          "updated_fields":["pv1_power","battery_soc"],"stale_fields":[]}}
    """.trimIndent()

    @Test
    fun `ws activated groups reach domain model`() {
        val data = WebSocketTelemetryMapper.toInverterData(WebSocketLiveParser.parse(wsFrame)!!)
        assertEquals(309.9f, data.pv1Voltage!!, 0.01f)
        assertEquals(2.6f, data.pv1Current!!, 0.01f)
        assertEquals(742.0f, data.pv1Power!!, 0.01f)
        assertEquals(1461.0f, data.pSun!!, 1f) // 742+383+336 from real WS keys
        assertEquals(76.3f, data.gridVoltageL1!!, 0.01f)
        assertEquals(20.8f, data.dailyGridImport!!, 0.01f)
        assertEquals(0.0f, data.dailyGridExport!!, 0.01f)
        assertEquals(785.1f, data.totalPvEnergy!!, 0.01f)
        assertNull(data.pLoad)
    }

    @Test
    fun `ws activated groups reach full telemetry categories`() {
        val merged = LiveDataFullMapper.merge(null, WebSocketLiveParser.parse(wsFrame)!!)
        assertEquals(742.0, merged.categories!!["pv"]!!["pv1_power"]!!.normalized_value)
        assertEquals(785.1, merged.categories!!["pv"]!!["total_energy"]!!.normalized_value)
        assertEquals(20.8, merged.categories!!["grid"]!!["import_energy"]!!.normalized_value)
        assertEquals("extended_poll", merged.categories!!["pv"]!!["pv1_power"]!!.origin)
        assertFalse(merged.categories!!["pv"]!!["pv1_power"]!!.carried_over)
        assertEquals(7L, merged.sequence)
    }

    @Test
    fun `rest activated groups reach repository model`() {
        val server = MockWebServer()
        server.start()
        try {
            val retrofit = Retrofit.Builder()
                .baseUrl(server.url("/").toString())
                .addConverterFactory(GsonConverterFactory.create(Gson()))
                .build()
            val repository = DataRepository(retrofit.create(ApiService::class.java))
            server.enqueue(MockResponse().setResponseCode(200).setBody("""
                {"pv1_voltage":309.9,"pv1_current":2.6,"pv1_power":742.0,
                 "pv2_power":383.0,"pv3_power":336.0,"daily_pv_energy":2.0,
                 "total_pv_energy_low":785.1,"grid_voltage_l1":76.3,
                 "daily_grid_import":20.8,"daily_grid_export":0.0,
                 "daily_battery_charge":14.0,"batt_soc":94.0,
                 "connection_status":true,"source":"deye_modbus",
                 "timestamp":"2026-11-29T10:00:00Z"}
            """.trimIndent()).addHeader("Content-Type", "application/json"))
            runBlocking {
                val result = repository.loadInverterData() as Result.Success
                assertEquals(309.9f, result.data.first.pv1Voltage!!, 0.01f)
                assertEquals(785.1f, result.data.first.totalPvEnergy!!, 0.01f)
                assertEquals(20.8f, result.data.first.dailyGridImport!!, 0.01f)
                assertNull(result.data.first.pLoad)
            }
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `viewmodel receives activated values`() {
        val vm = MainViewModel(DataRepository(null))
        vm.onLiveDataMessage(WebSocketLiveParser.parse(wsFrame)!!)
        val state = vm.uiState.value as InverterUiState.Success
        assertEquals(742.0f, state.data.pv1Power!!, 0.01f)
        assertEquals(20.8f, state.data.dailyGridImport!!, 0.01f)
        assertEquals(742.0, vm.fullTelemetry.value!!.categories!!["pv"]!!["pv1_power"]!!.normalized_value)
    }

    @Test
    fun `missing groups stay null and zero is not missing`() {
        val data = WebSocketTelemetryMapper.toInverterData(
            WebSocketLiveParser.parse("""
                {"type":"live_data","data":{"daily_grid_export":{${wsValue(0.0, "kWh", 77)}}},
                 "status":{"source":"deye_modbus","connection_status":true}}
            """.trimIndent())!!
        )
        assertNotNull(data.dailyGridExport)
        assertEquals(0.0f, data.dailyGridExport!!, 0.001f)
        assertNull(data.pv1Power)
        assertNull(data.gridVoltageL1)
    }
}
