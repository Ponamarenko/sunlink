package com.sunlink.svitgrid.data.dto

import com.sunlink.svitgrid.data.map.WsToFullFieldMap

/**
 * Объединяет кадр WebSocket `/ws` с категориальной моделью `/api/telemetry/full`.
 *
 * Новые значения приходят только из реального кадра; отсутствующие поля
 * остаются null. Расчётные поля не создаются на основе неполных данных.
 */
object LiveDataFullMapper {
    fun merge(current: TelemetryFullDto?, message: LiveDataMessageDto): TelemetryFullDto {
        val categories = current?.categories?.toMutableMap()?.mapValues { entry ->
            entry.value?.toMutableMap() ?: mutableMapOf()
        }?.toMutableMap() ?: mutableMapOf()

        val updatedFields = message.status?.updated_fields.orEmpty().toSet()
        val staleFields = message.status?.stale_fields.orEmpty().toSet()
        message.data.orEmpty().forEach { (parameter, measurement) ->
            WsToFullFieldMap.targets(parameter).forEach { target ->
                val (category, field) = target.split('.', limit = 2)
                val bucket = categories.getOrPut(category) { mutableMapOf() }
                bucket[field] = MeasurementValueDto(
                    raw_value = measurement.raw_value,
                    normalized_value = measurement.normalized_value,
                    unit = measurement.unit,
                    confidence = measurement.confidence,
                    quality = measurement.quality,
                    address = measurement.address,
                    // Конкретное поле, а не envelope: старое значение не молодеет.
                    timestamp = measurement.last_updated ?: measurement.timestamp,
                    verification = measurement.verification,
                    last_updated = measurement.last_updated,
                    origin = measurement.origin
                        ?: if (parameter in updatedFields) "ws_live"
                        else if (parameter in staleFields) "carried_over" else null,
                    carried_over = measurement.carried_over || parameter in staleFields
                )
            }
        }

        val updateTime = message.status?.last_update ?: message.timestamp
        val stale = message.status?.stale ?: if (TelemetryFreshness.instantOf(updateTime) == null) {
            // Если время не разобрано, сохраняем последнее известное состояние REST.
            current?.stale ?: false
        } else {
            TelemetryFreshness.isStale(updateTime)
        }

        return TelemetryFullDto(
            source = message.status?.source ?: current?.source,
            timestamp = updateTime ?: current?.timestamp,
            connection_status = message.status?.connection_status ?: current?.connection_status,
            stale = stale,
            inverter_id = message.status?.inverter_id ?: current?.inverter_id,
            categories = categories,
            sequence = message.sequence ?: current?.sequence
        )
    }
}
