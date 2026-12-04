package com.sunlink.svitgrid.ui.redesign

import com.sunlink.svitgrid.data.dto.MeasurementValueDto

/**
 * Stage 91 — unified parameter catalog semantics (mirrors Web `parameters.js`
 * and the Stage 64 register catalog). Classifies data that already exists in
 * `/api/telemetry/full`; never invents values and never upgrades a register's
 * confidence level (Stage 64 CONFLICT/UNKNOWN remains unavailable).
 */
enum class ParamGroupKey(val id: String, val label: String) {
    INVERTER("inverter", "Інвертор"),
    PV("solar", "Сонце (PV)"),
    BATTERY("battery", "Батарея"),
    GRID("grid", "Мережа"),
    LOAD("load", "Навантаження"),
    ENERGY("energy", "Енергія"),
    TEMPERATURE("temperature", "Температура"),
    STATUS("status", "Стан"),
    SYSTEM("system", "Система"),
}

object StatusLabels {
    const val UNAVAILABLE = "Недоступно"
    const val UNVERIFIED = "Перевіряється"
    const val STALE = "Застаріло"
    const val CARRIED = "Оновлюється"
    const val MODEL = "Сумісне з моделлю"
    const val VERIFIED = "Підтверджено"
}

object ParameterCatalog {
    val groups: List<ParamGroupKey> = ParamGroupKey.entries.toList()

    /** reg 150: 75.8 V in responses vs ~231.7 V in the model table. */
    fun isUnverified(category: String, field: String): Boolean =
        category.equals("grid", ignoreCase = true) && field.equals("voltage_l1", ignoreCase = true)

    fun available(value: MeasurementValueDto?): Boolean {
        val number = value?.normalized_value ?: return false
        return number.isFinite() && value.quality != "unavailable" && value.quality != "error"
    }

    /** Same grouping as Web `groupOf`. */
    fun groupOf(category: String, field: String): ParamGroupKey {
        val c = category.lowercase()
        val f = field.lowercase()
        return when {
            f.contains("temp") -> ParamGroupKey.TEMPERATURE
            f.contains("energy") || f.startsWith("daily_") -> ParamGroupKey.ENERGY
            c == "battery" -> ParamGroupKey.BATTERY
            c == "pv" || c == "solar" -> ParamGroupKey.PV
            c == "grid" -> ParamGroupKey.GRID
            c == "load" -> ParamGroupKey.LOAD
            c == "inverter" -> if (f.contains("status") || f.contains("state") ||
                f.contains("fault") || f.contains("warning")) ParamGroupKey.STATUS else ParamGroupKey.INVERTER
            c == "status" || c == "warnings" || c == "errors" -> ParamGroupKey.STATUS
            else -> ParamGroupKey.SYSTEM
        }
    }

    fun statusOf(
        value: MeasurementValueDto?,
        globalStale: Boolean = false,
        category: String = "",
        field: String = "",
    ): String = when {
        isUnverified(category, field) -> StatusLabels.UNVERIFIED
        !available(value) -> StatusLabels.UNAVAILABLE
        globalStale || value?.quality == "stale" -> StatusLabels.STALE
        value?.carried_over == true -> StatusLabels.CARRIED
        value?.confidence?.lowercase() in setOf("physically_verified", "corroborated", "verified") -> StatusLabels.VERIFIED
        else -> StatusLabels.MODEL
    }

    fun unitOf(value: MeasurementValueDto?): String = value?.unit?.trim().orEmpty()

    internal fun matches(item: ParamItem, needle: String): Boolean {
        if (needle.isBlank()) return true
        return listOf(item.label, item.apiName, item.category, item.value?.unit.orEmpty())
            .any { it.contains(needle, ignoreCase = true) }
    }
}
