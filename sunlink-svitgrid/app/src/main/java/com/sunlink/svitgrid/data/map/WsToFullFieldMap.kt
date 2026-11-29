package com.sunlink.svitgrid.data.map

/**
 * Соответствие имён параметров backend (`/ws` → `data` keys, см.
 * `/api/telemetry/catalog.items[].api_name`) полям категориальной модели
 * `/api/telemetry/full`.
 *
 * Один параметр может наполнять несколько алиасов: backend сам дублирует
 * daily_pv_energy в `pv.daily_energy` и `energy.daily_generation`.
 * Неизвестные имена намеренно игнорируются — неизвестное значение не должно
 * появляться в UI как измеренное.
 */
object WsToFullFieldMap {
    private val map = mapOf(
        "daily_battery_charge" to listOf("battery.daily_charge_energy"),
        "daily_battery_discharge" to listOf("battery.daily_discharge_energy"),
        "total_battery_charge_low" to listOf("battery.total_charge_energy"),
        "total_battery_discharge_low" to listOf("battery.total_discharge_energy"),
        "battery_current" to listOf("battery.current"),
        "battery_power" to listOf("battery.power"),
        "battery_soc" to listOf("battery.soc"),
        "battery_status" to listOf("battery.status", "status.battery"),
        "battery_temperature" to listOf("battery.temperature"),
        "battery_voltage" to listOf("battery.voltage"),
        "daily_grid_import" to listOf("grid.import_energy", "energy.daily_grid_import"),
        "daily_grid_export" to listOf("grid.export_energy", "energy.daily_grid_export"),
        "grid_connected" to listOf("grid.connected", "status.grid"),
        "grid_current_l1" to listOf("grid.current_l1"),
        "grid_current_l2" to listOf("grid.current_l2"),
        "grid_frequency" to listOf("grid.frequency"),
        "grid_power" to listOf("grid.power"),
        "grid_voltage_l1" to listOf("grid.voltage_l1"),
        "grid_voltage_l2" to listOf("grid.voltage_l2"),
        "load_current" to listOf("load.current"),
        "load_power" to listOf("load.power"),
        "load_voltage" to listOf("load.voltage"),
        "ac_temperature" to listOf("inverter.ac_temperature"),
        // Stage 64: подготовленные read-only группы; конфликтные адреса останутся
        // null, пока сервер не publish их как достоверные.
        "inverter_power" to listOf("inverter.active_power"),
        "generator_power" to listOf("energy.generator_power"),
        "pv4_power" to listOf("pv.pv4_power"),
        "bms_soc" to listOf("bms.soc"),
        "bms_voltage" to listOf("bms.voltage"),
        "bms_current" to listOf("bms.current"),
        "bms_charge_voltage" to listOf("bms.charge_voltage"),
        "bms_discharge_voltage" to listOf("bms.discharge_voltage"),
        "dc_temperature" to listOf("inverter.dc_temperature"),
        "daily_pv_energy" to listOf("pv.daily_energy", "energy.daily_generation"),
        "total_pv_energy_low" to listOf("pv.total_energy", "energy.total_generation"),
        // Stage 63: расчётная PV-сумма теперь приходит и через WS.
        "pv_total_power" to listOf("pv.total_power"),
        "pv1_current" to listOf("pv.pv1_current"),
        "pv1_power" to listOf("pv.pv1_power"),
        "pv1_voltage" to listOf("pv.pv1_voltage"),
        "pv2_current" to listOf("pv.pv2_current"),
        "pv2_power" to listOf("pv.pv2_power"),
        "pv2_voltage" to listOf("pv.pv2_voltage"),
        "pv3_current" to listOf("pv.pv3_current"),
        "pv3_power" to listOf("pv.pv3_power"),
        "pv3_voltage" to listOf("pv.pv3_voltage")
    )

    /** Все поля full-модели, которые реально наполняет данный WS-параметр. */
    fun targets(parameter: String): List<String> = map[parameter].orEmpty()
}
