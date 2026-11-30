package com.sunlink.svitgrid.integration

import com.sunlink.svitgrid.data.dto.LiveDataFullMapper
import com.sunlink.svitgrid.data.dto.WebSocketLiveParser
import com.sunlink.svitgrid.ui.redesign.fieldStatusLabel
import com.sunlink.svitgrid.ui.redesign.isConfirmed
import com.sunlink.svitgrid.ui.redesign.isFieldStale
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.time.Instant

/** FIX — стабильное отображение PV без мигания при carried_over/stale. */
class Stage70FlickerFixTest {

    private fun measurement(value: Double, timestamp: String, carried: Boolean, quality: String = "valid") = """
        "normalized_value":$value,"unit":"W","confidence":"physically_verified",
        "quality":"$quality","address":186,"timestamp":"$timestamp",
        "last_updated":"$timestamp","origin":"extended_poll","carried_over":$carried
    """.trimIndent()

    private fun frame(pv1: Double, timestamp: String, carried: Boolean, includePv: Boolean = true): String {
        val data = if (includePv) """
            "pv1_power":{${measurement(pv1, timestamp, carried)}},
            "pv2_power":{${measurement(94.0, timestamp, carried)}},
            "pv3_power":{${measurement(77.0, timestamp, carried)}},
            "pv_total_power":{${measurement(334.0, timestamp, false)}},
            "daily_pv_energy":{${measurement(0.2, timestamp, carried)}},
            "total_pv_energy_low":{${measurement(792.2, timestamp, carried)}}
        """.trimIndent() else """"battery_soc":{${measurement(96.0, timestamp, false)}}"""
        return """
            {"type":"live_data","sequence":1,"data":{$data},
             "status":{"connection_status":true,"source":"deye_modbus",
             "last_update":"$timestamp","stale":false}}
        """.trimIndent()
    }

    private fun merge(json: String, current: com.sunlink.svitgrid.data.dto.TelemetryFullDto? = null) =
        LiveDataFullMapper.merge(current, WebSocketLiveParser.parse(json)!!)

    @Test
    fun `fresh then carried then stale keeps the value and changes only status`() {
        val freshTs = Instant.now().minusSeconds(30).toString()
        val oldTs = Instant.now().minusSeconds(7200).toString()

        val fresh = merge(frame(163.0, freshTs, carried = false))
        val freshItem = fresh.categories!!["pv"]!!["pv1_power"]!!
        assertEquals(163.0, freshItem.normalized_value)
        assertTrue(isConfirmed(freshItem, false))
        assertEquals("Підтверджено", fieldStatusLabel(freshItem, false))

        val carried = merge(frame(163.0, freshTs, carried = true), fresh)
        val carriedItem = carried.categories!!["pv"]!!["pv1_power"]!!
        assertEquals(163.0, carriedItem.normalized_value)
        assertTrue(carriedItem.carried_over)
        assertEquals("Підтверджено", fieldStatusLabel(carriedItem, false))

        val stale = merge(frame(163.0, oldTs, carried = true), carried)
        val staleItem = stale.categories!!["pv"]!!["pv1_power"]!!
        assertEquals("value must NOT disappear", 163.0, staleItem.normalized_value!!, 0.0)
        assertFalse(isConfirmed(staleItem, false))
        assertTrue(isFieldStale(staleItem, false))
        assertEquals("Дані застаріли", fieldStatusLabel(staleItem, false))
    }

    @Test
    fun `new value replaces old without emptying the card`() {
        val now = Instant.now().toString()
        val before = merge(frame(163.0, now, carried = true))
        val after = merge(frame(742.0, now, carried = false), before)
        assertEquals(742.0, after.categories!!["pv"]!!["pv1_power"]!!.normalized_value)
        assertEquals("Підтверджено", fieldStatusLabel(after.categories!!["pv"]!!["pv1_power"]!!, false))
    }

    @Test
    fun `incomplete ws frame preserves all previously received pv fields`() {
        val now = Instant.now().minusSeconds(30).toString()
        val before = merge(frame(163.0, now, carried = false))
        val partial = merge(frame(0.0, now, carried = false, includePv = false), before)
        val pv = partial.categories!!["pv"]!!
        assertEquals(163.0, pv["pv1_power"]!!.normalized_value)
        assertEquals(94.0, pv["pv2_power"]!!.normalized_value)
        assertEquals(77.0, pv["pv3_power"]!!.normalized_value)
        assertEquals(334.0, pv["total_power"]!!.normalized_value)
        assertEquals(0.2, pv["daily_energy"]!!.normalized_value)
        assertEquals(792.2, pv["total_energy"]!!.normalized_value)
    }

    @Test
    fun `solar screen never gates displayed value behind confirmation`() {
        val source = File("src/main/java/com/sunlink/svitgrid/ui/redesign/SolarScreen.kt").readText()
        assertTrue(source.contains("telemetryDisplayNumber(powerItem)"))
        assertTrue(source.contains("telemetryDisplayNumber(voltageItem)"))
        assertTrue(source.contains("telemetryDisplayNumber(currentItem)"))
        assertFalse(source.contains("if (status == \"Підтверджено\") telemetryNumber"))
        assertTrue(source.contains("fieldStatusLabel(powerItem, stale)"))
    }
}
