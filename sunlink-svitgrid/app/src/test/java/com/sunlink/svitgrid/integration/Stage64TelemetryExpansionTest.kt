package com.sunlink.svitgrid.integration

import com.google.gson.Gson
import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.data.dto.WebSocketTelemetryMapper
import com.sunlink.svitgrid.data.map.WsToFullFieldMap
import com.sunlink.svitgrid.data.model.InverterData
import com.sunlink.svitgrid.data.model.Result
import com.sunlink.svitgrid.data.repository.DataRepository
import com.sunlink.svitgrid.network.ApiService
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.*
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.io.File

/** Stage 64 — подготовка Android к расширенной read-only телеметрии. */
class Stage64TelemetryExpansionTest {

    private val wsFrame = """
        {"type":"live_data","data":{
          "battery_soc":{"normalized_value":94.0,"unit":"%","quality":"valid"},
          "inverter_power":{"normalized_value":1200.0,"unit":"W","quality":"valid"},
          "load_voltage":{"normalized_value":230.1,"unit":"V","quality":"valid"},
          "load_frequency":{"normalized_value":50.0,"unit":"Hz","quality":"valid"},
          "generator_power":{"normalized_value":0.0,"unit":"W","quality":"valid"},
          "bms_soc":{"normalized_value":93.5,"unit":"%","quality":"valid"},
          "bms_voltage":{"normalized_value":53.1,"unit":"V","quality":"valid"},
          "bms_current":{"normalized_value":3.2,"unit":"A","quality":"valid"},
          "pv4_power":{"normalized_value":null,"unit":"W","quality":"unavailable"}
        },"status":{"connection_status":true,"source":"deye_modbus",
          "last_update":"2026-11-29T10:00:00Z"}}
    """.trimIndent()

    @Test
    fun `ws new readonly fields map to domain model`() {
        val data = WebSocketTelemetryMapper.toInverterData(WebSocketLiveParser.parse(wsFrame)!!)
        assertEquals(1200.0f, data.inverterPower!!, 0.001f)
        assertEquals(230.1f, data.loadVoltage!!, 0.001f)
        assertEquals(50.0f, data.loadFrequency!!, 0.001f)
        assertEquals(0.0f, data.generatorPower!!, 0.001f)
        assertEquals(93.5f, data.bmsSoc!!, 0.001f)
        assertEquals(53.1f, data.bmsVoltage!!, 0.001f)
        assertEquals(3.2f, data.bmsCurrent!!, 0.001f)
        assertNull(data.pv4Power)
        assertEquals(94.0f, data.batterySoc!!, 0.001f)
    }

    @Test
    fun `flat rest new fields map through repository`() {
        val server = MockWebServer()
        server.start()
        try {
            val retrofit = Retrofit.Builder()
                .baseUrl(server.url("/").toString())
                .addConverterFactory(GsonConverterFactory.create(Gson()))
                .build()
            val repo = DataRepository(retrofit.create(ApiService::class.java))
            server.enqueue(MockResponse().setResponseCode(200).setBody("""
                {"inverter_power":1200.0,"load_voltage":230.1,"load_frequency":50.0,
                 "generator_power":0.0,"bms_soc":93.5,"bms_voltage":53.1,
                 "bms_current":3.2,"batt_soc":94.0,"connection_status":true,
                 "source":"deye_modbus","timestamp":"2026-11-29T10:00:00Z"}
            """.trimIndent()).addHeader("Content-Type", "application/json"))
            runBlocking {
                val result = repo.loadInverterData() as Result.Success
                assertEquals(1200.0f, result.data.first.inverterPower!!, 0.001f)
                assertEquals(93.5f, result.data.first.bmsSoc!!, 0.001f)
                assertEquals(0.0f, result.data.first.generatorPower!!, 0.001f)
                assertNull(result.data.first.pv4Power)
            }
        } finally {
            server.shutdown()
        }
    }

    @Test
    fun `unavailable fields stay null and zero stays distinct`() {
        val data = InverterData()
        assertNull(data.inverterPower)
        assertNull(data.bmsSoc)
        assertNull(data.pv4Power)

        val zero = WebSocketTelemetryMapper.toInverterData(
            WebSocketLiveParser.parse(
                """{"type":"live_data","data":{"inverter_power":{"normalized_value":0.0,
                   "unit":"W","quality":"valid"}},"status":{"source":"deye_modbus",
                   "connection_status":true}}"""
            )!!
        )
        assertNotNull(zero.inverterPower)
        assertEquals(0.0f, zero.inverterPower!!, 0.001f)
    }

    @Test
    fun `ws to full map covers prepared groups`() {
        for (key in listOf(
            "inverter_power", "generator_power", "pv4_power",
            "bms_soc", "bms_voltage", "bms_current",
            "bms_charge_voltage", "bms_discharge_voltage"
        )) {
            assertTrue("No full-model target for $key", WsToFullFieldMap.targets(key).isNotEmpty())
        }
    }

    @Test
    fun `catalog has 96 readonly parameters and excludes controls`() {
        val path = File("../docs/stages/stage64-parameter-catalog.json")
        assertTrue("catalog missing", path.exists())
        val text = path.readText()
        assertTrue(text.contains("\"read_only_parameters\": 96"))
        assertTrue(text.contains("\"inverter_parameters\": 57"))
        assertTrue(text.contains("\"battery_module_parameters\": 39"))
        assertTrue(text.contains("\"excluded_rw_controls\": 52"))
        assertTrue(text.contains("SUNLINK_STAGE64_EXTENDED") || text.contains("stage64_readonly_candidate"))
    }
}
