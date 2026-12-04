package com.sunlink.svitgrid.ui.redesign

/**
 * Stage 93 — read-only control capability catalog. Mirrors Web `control.js`
 * and backend `control_capability.py`. No command can be executed from here.
 * A family register map is never model confirmation for AM3.
 */
enum class ControlConfidence(val id: String) {
    CONFIRMED_MODEL("CONFIRMED_MODEL"),
    CONFIRMED_FAMILY("CONFIRMED_FAMILY"),
    INDEPENDENT_SOURCE("INDEPENDENT_SOURCE"),
    CONFLICT("CONFLICT"),
    UNKNOWN("UNKNOWN"),
}

data class ControlCapability(
    val id: String,
    val name: String,
    val group: String,
    val address: Int,
    val count: Int,
    val fc: Int,
    val type: String,
    val scale: Double,
    val unit: String,
    val min: Double,
    val max: Double,
    val confidence: ControlConfidence,
    val risk: String,
    val note: String,
)

object ControlCatalog {
    const val SOURCE = "docs/stages/stage62-parameter-catalog.json; docs/modbus-register-map.md"
    val levels: List<ControlConfidence> = ControlConfidence.entries.toList()

    val capabilities: List<ControlCapability> = listOf(
        ControlCapability("config.max_solar_power_limit", "Обмеження PV потужності", "Config", 230, 1, 6, "uint16", 1.0, "W", 0.0, 12000.0, ControlConfidence.UNKNOWN, "high", "CODE_ONLY у Stage 62; write function у legacy gateway. AM3 не підтверджено."),
        ControlCapability("config.max_charge_current", "Макс. струм заряду", "Config", 232, 1, 6, "uint16", 1.0, "A", 0.0, 200.0, ControlConfidence.UNKNOWN, "high", "CODE_ONLY; write function у legacy gateway. AM3 не підтверджено."),
        ControlCapability("config.max_discharge_current", "Макс. струм розряду", "Config", 233, 1, 6, "uint16", 1.0, "A", 0.0, 200.0, ControlConfidence.UNKNOWN, "high", "CODE_ONLY; write function у legacy gateway. AM3 не підтверджено."),
        ControlCapability("tou.global_enable", "TOU: увімкнення", "TOU", 248, 1, 6, "uint16", 1.0, "bitfield", 0.0, 255.0, ControlConfidence.CONFLICT, "high", "V118: bit0 on/off, bits1-7 weekdays; legacy: 0/1. AM3 не підтверджено."),
        ControlCapability("tou.time_1", "TOU: час слоту 1", "TOU", 250, 1, 6, "uint16", 1.0, "HHMM", 0.0, 2359.0, ControlConfidence.CONFLICT, "medium", "Слоти 250–255 HHMM; AM3 не підтверджено."),
        ControlCapability("tou.power_1_or_soc_legacy", "TOU: потужність/SOC слоту 1", "TOU", 256, 1, 6, "uint16", 1.0, "W or %", 0.0, 100.0, ControlConfidence.CONFLICT, "critical", "Legacy: SOC@256; kbialek/V118/MarkLabs: Power@256, SOC@268."),
        ControlCapability("tou.power_2_or_legacy", "TOU: потужність слоту 2", "TOU", 257, 1, 6, "uint16", 1.0, "W", 0.0, 12000.0, ControlConfidence.CONFLICT, "critical", "Зсув індексів legacy vs незалежні карти. AM3 не підтверджено."),
        ControlCapability("tou.power_3_or_grid_charge_legacy", "TOU: слот 3 / grid charge", "TOU", 258, 1, 6, "uint16", 1.0, "W or flag", 0.0, 12000.0, ControlConfidence.CONFLICT, "critical", "Legacy: grid_charge_1; V118: power point 3. Семантика не підтверджена."),
        ControlCapability("tou.voltage_1", "TOU: напруга слоту 1", "TOU", 262, 1, 6, "uint16", 0.01, "V", 0.0, 300.0, ControlConfidence.INDEPENDENT_SOURCE, "high", "Слоти 262–267; у проєкті не читалося. AM3 не підтверджено."),
        ControlCapability("tou.soc_1", "TOU: SOC слоту 1", "TOU", 268, 1, 6, "uint16", 1.0, "%", 0.0, 100.0, ControlConfidence.INDEPENDENT_SOURCE, "high", "Слоти 268–273; незалежні джерела згодні, legacy використовував 256."),
        ControlCapability("tou.enable_1", "TOU: увімкнення слоту 1", "TOU", 274, 1, 6, "uint16", 1.0, "bitfield", 0.0, 255.0, ControlConfidence.INDEPENDENT_SOURCE, "high", "Слоти 274–279; V118 bit0 grid, bit1 gen. Ніколи не читалося."),
    )

    fun counts(): Map<String, Int> = levels.associate { level ->
        level.id to capabilities.count { it.confidence == level }
    }

    /** Always false: no write functions implementation exists on Android. */
    fun canExecute(): Boolean = false
}
