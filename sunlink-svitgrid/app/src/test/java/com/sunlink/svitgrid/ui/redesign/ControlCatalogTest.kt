package com.sunlink.svitgrid.ui.redesign

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ControlCatalogTest {
    @Test
    fun `matrix has 11 capabilities and no AM3 confirmed command`() {
        assertEquals(11, ControlCatalog.capabilities.size)
        val counts = ControlCatalog.counts()
        assertEquals(0, counts["CONFIRMED_MODEL"])
        assertEquals(0, counts["CONFIRMED_FAMILY"])
        assertEquals(3, counts["INDEPENDENT_SOURCE"])
        assertEquals(5, counts["CONFLICT"])
        assertEquals(3, counts["UNKNOWN"])
        assertEquals(5, ControlCatalog.levels.size)
    }

    @Test
    fun `soc at 256 conflict is not upgraded`() {
        val legacy = ControlCatalog.capabilities.first { it.id == "tou.power_1_or_soc_legacy" }
        val soc = ControlCatalog.capabilities.first { it.id == "tou.soc_1" }
        assertEquals(256, legacy.address)
        assertEquals(268, soc.address)
        assertEquals(ControlConfidence.CONFLICT, legacy.confidence)
        assertEquals("critical", legacy.risk)
        assertEquals(ControlConfidence.INDEPENDENT_SOURCE, soc.confidence)
    }

    @Test
    fun `no execution is possible from Android`() {
        assertFalse(ControlCatalog.canExecute())
        assertTrue(ControlCatalog.capabilities.all { it.fc == 6 })
        assertTrue(ControlCatalog.capabilities.none {
            it.confidence == ControlConfidence.CONFIRMED_MODEL || it.confidence == ControlConfidence.CONFIRMED_FAMILY
        })
    }

    @Test
    fun `addresses are limited to documented control registers`() {
        val addresses = ControlCatalog.capabilities.map { it.address }.toSet()
        assertEquals(
            setOf(230, 232, 233, 248, 250, 256, 257, 258, 262, 268, 274),
            addresses,
        )
    }
}
