package com.sunlink.svitgrid.ui.redesign

import com.sunlink.svitgrid.data.dto.MeasurementValueDto
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ParameterCatalogTest {
    @Test
    fun `catalog has exactly nine groups matching Web parameters js`() {
        assertEquals(9, ParameterCatalog.groups.size)
        assertEquals(
            listOf("inverter", "solar", "battery", "grid", "load", "energy", "temperature", "status", "system"),
            ParameterCatalog.groups.map { it.id },
        )
        assertEquals("Батарея", ParamGroupKey.BATTERY.label)
    }

    @Test
    fun `status labels match Web catalog`() {
        assertEquals("Недоступно", StatusLabels.UNAVAILABLE)
        assertEquals("Перевіряється", StatusLabels.UNVERIFIED)
        assertEquals("Застаріло", StatusLabels.STALE)
        assertEquals("Оновлюється", StatusLabels.CARRIED)
        assertEquals("Сумісне з моделлю", StatusLabels.MODEL)
        assertEquals("Підтверджено", StatusLabels.VERIFIED)
    }

    @Test
    fun `grouping matches Web groupOf`() {
        assertEquals(ParamGroupKey.TEMPERATURE, ParameterCatalog.groupOf("inverter", "dc_temperature"))
        assertEquals(ParamGroupKey.ENERGY, ParameterCatalog.groupOf("energy", "daily_generation"))
        assertEquals(ParamGroupKey.PV, ParameterCatalog.groupOf("pv", "pv1_power"))
        assertEquals(ParamGroupKey.BATTERY, ParameterCatalog.groupOf("battery", "soc"))
        assertEquals(ParamGroupKey.GRID, ParameterCatalog.groupOf("grid", "power"))
        assertEquals(ParamGroupKey.LOAD, ParameterCatalog.groupOf("load", "power"))
        assertEquals(ParamGroupKey.STATUS, ParameterCatalog.groupOf("inverter", "operating_state"))
        assertEquals(ParamGroupKey.SYSTEM, ParameterCatalog.groupOf("system", "last_poll"))
    }

    @Test
    fun `unavailable values never become real zeros`() {
        val value = MeasurementValueDto(
            normalized_value = null, unit = "V",
            quality = "unavailable", confidence = "model_compatible", origin = "extended_poll",
        )
        assertFalse(ParameterCatalog.available(value))
        assertEquals(StatusLabels.UNAVAILABLE, ParameterCatalog.statusOf(value))
        assertEquals(StatusLabels.UNVERIFIED, ParameterCatalog.statusOf(value, false, "grid", "voltage_l1"))
    }

    @Test
    fun `confidence is never upgraded beyond the measured value`() {
        val model = MeasurementValueDto(
            normalized_value = 11.4, unit = "V",
            quality = "valid", confidence = "model_compatible", origin = "extended_poll",
        )
        assertEquals(StatusLabels.MODEL, ParameterCatalog.statusOf(model, false, "pv", "pv1_voltage"))
        val verified = model.copy(confidence = "physically_verified")
        assertEquals(StatusLabels.VERIFIED, ParameterCatalog.statusOf(verified, false, "pv", "pv1_power"))
        assertEquals(StatusLabels.STALE, ParameterCatalog.statusOf(model, true, "pv", "pv1_voltage"))
        assertEquals("V", ParameterCatalog.unitOf(model))
    }
}
