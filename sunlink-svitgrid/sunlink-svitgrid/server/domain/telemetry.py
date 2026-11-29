"""
SunLink — единый формат телеметрии для всех источников данных (этап 16).

Demo, mock и физический Modbus-источник возвращают один и тот же тип.
Отсутствующее измерение остаётся None — никогда не 0.0. Каждое значение несёт
timestamp, quality и confidence; источник помещается явно.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .models import DataSource


def utc_now_iso() -> str:
    """Единый формат timestamp: ISO-8601 UTC."""
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class TelemetryValue:
    """Одно измерение в едином формате."""

    parameter_name: str
    normalized_value: Optional[float]
    unit: str
    timestamp: str
    confidence: str
    quality: str
    raw_value: Optional[int] = None
    register_address: Optional[int] = None
    verification: Optional[str] = None
    # Stage 63: происхождение и актуальность КОНКРЕТНОГО поля. Общий sequence
    # snapshot не означает, что каждое значение было прочитано заново.
    last_updated: Optional[str] = None
    origin: Optional[str] = None
    carried_over: bool = False

    @property
    def present(self) -> bool:
        return self.normalized_value is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "raw_value": self.raw_value,
            "normalized_value": self.normalized_value,
            "unit": self.unit,
            "confidence": self.confidence,
            "quality": self.quality,
            "address": self.register_address,
            "timestamp": self.timestamp,
            "verification": self.verification,
            "last_updated": self.last_updated or self.timestamp,
            "origin": self.origin,
            "carried_over": self.carried_over,
        }


@dataclass(frozen=True)
class TelemetrySnapshot:
    """Снимок телеметрии от одного источника."""

    inverter_id: str
    source: DataSource
    timestamp: str
    connection_ok: bool
    values: Dict[str, TelemetryValue]
    error: Optional[str] = None
    # Последние достоверные данные, показанные после потери связи (этап 20).
    stale: bool = False

    def _pv_total_item(self) -> Optional[Dict[str, Any]]:
        """Сумма реально доступных PV-мощностей; None если их нет вообще."""
        powers = [
            self.values[name].normalized_value
            for name in ("pv1_power", "pv2_power", "pv3_power")
            if name in self.values and self.values[name].normalized_value is not None
        ]
        if not powers or any(
            not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf"))
            for v in powers
        ):
            return None
        return {
            "raw_value": None,
            "normalized_value": float(sum(powers)),
            "unit": "W",
            "confidence": "calculated",
            "quality": "valid",
            "address": None,
            "timestamp": self.timestamp,
            "verification": None,
            "last_updated": self.timestamp,
            "origin": "calculated",
            "carried_over": False,
        }

    def to_read_all_dict(self) -> Dict[str, Any]:
        """Формат совместим с /api/live/raw, /ws и Android DTO.

        Stage 63: расчётная PV-сумма доступна и здесь — WS-клиент получает
        `pv_total_power` вместо отсутствовавшего `p_sun`.
        """
        result = {name: value.to_dict() for name, value in self.values.items()}
        pv_total = self._pv_total_item()
        if pv_total is not None:
            result["pv_total_power"] = pv_total
        return result

    def to_full_dict(self) -> Dict[str, Any]:
        """Полная категориальная модель телеметрии для API/Android.

        Каждое отсутствующее значение остаётся None — никогда 0.0.
        Расчётные поля помечаются confidence='calculated' и не выдаются
        за измеренные.
        """
        categories: Dict[str, Dict[str, Optional[str]]] = {
            "pv": {
                "pv1_voltage": "pv1_voltage", "pv1_current": "pv1_current",
                "pv1_power": "pv1_power", "pv2_voltage": "pv2_voltage",
                "pv2_current": "pv2_current", "pv2_power": "pv2_power",
                "pv3_voltage": "pv3_voltage", "pv3_current": "pv3_current",
                "pv3_power": "pv3_power", "daily_energy": "daily_pv_energy",
                "total_energy": "total_pv_energy_low", "status": "pv_status",
            },
            "battery": {
                "soc": "battery_soc", "voltage": "battery_voltage",
                "current": "battery_current", "power": "battery_power",
                "temperature": "battery_temperature", "status": "battery_status",
                "daily_charge_energy": "daily_battery_charge",
                "daily_discharge_energy": "daily_battery_discharge",
                "total_charge_energy": "total_battery_charge_low",
                "total_discharge_energy": "total_battery_discharge_low",
            },
            "grid": {
                "power": "grid_power", "voltage_l1": "grid_voltage_l1",
                "voltage_l2": "grid_voltage_l2", "frequency": "grid_frequency",
                "current_l1": "grid_current_l1", "current_l2": "grid_current_l2",
                "internal_ct_l1": "internal_ct_l1_power",
                "internal_ct_l2": "internal_ct_l2_power",
                "external_ct_l1": "external_ct_l1_power",
                "external_ct_l2": "external_ct_l2_power",
                "import_power": "grid_import_power",
                "export_power": "grid_export_power",
                "import_energy": "daily_grid_import",
                "export_energy": "daily_grid_export",
                "connected": "grid_connected",
            },
            "load": {
                "power": "load_power", "voltage": "load_voltage",
                "current": "load_current", "frequency": "load_frequency",
                "power_factor": "load_power_factor", "energy": "load_energy",
                "total_energy": "load_total_energy", "status": "load_status",
            },
            "inverter": {
                "dc_temperature": "dc_temperature",
                "ac_temperature": "ac_temperature",
                "dc_voltage": "inverter_dc_voltage",
                "ac_voltage": "inverter_ac_voltage",
                "ac_current": "inverter_ac_current",
                "ac_frequency": "inverter_ac_frequency",
                "active_power": "inverter_active_power",
                "reactive_power": "inverter_reactive_power",
                "apparent_power": "inverter_apparent_power",
                "power_factor": "inverter_power_factor",
                "operating_state": "inverter_operating_state",
                "fault_code": "inverter_fault_code",
                "warning_code": "inverter_warning_code",
                "communication_status": "inverter_communication_status",
                "efficiency": "inverter_efficiency",
            },
            "energy": {
                "daily_generation": "daily_pv_energy",
                "total_generation": "total_pv_energy_low",
                "daily_consumption": "load_energy",
                "daily_grid_import": "daily_grid_import",
                "daily_grid_export": "daily_grid_export",
                "total_grid_import": "total_grid_import_low",
                "total_grid_export": "total_grid_export_low",
            },
            "status": {
                "battery": "battery_status",
                "pv": "pv_status",
                "grid": "grid_connected",
                "load": "load_status",
                "inverter": "inverter_operating_state",
            },
            "warnings": {
                "inverter": "inverter_warning_code",
                "battery": "battery_alarm",
            },
            "errors": {
                "inverter": "inverter_fault_code",
                "modbus": "modbus_error",
            },
            "system": {
                "communication": "inverter_communication_status",
                "last_poll": "last_poll_timestamp",
                "active_registers": "active_registers_count",
            },
        }

        def item(name: str) -> Optional[Dict[str, Any]]:
            value = self.values.get(name)
            return value.to_dict() if value is not None else None

        result: Dict[str, Any] = {
            "source": self.source.value,
            "timestamp": self.timestamp,
            "connection_status": self.connection_ok,
            "stale": self.stale,
            "inverter_id": self.inverter_id,
            "categories": {
                category: {out_name: item(param) for out_name, param in fields.items()}
                for category, fields in categories.items()
            },
        }
        # p_sun: только при полном наборе трёх PV-мощностей; иначе None.
        result["categories"]["pv"]["total_power"] = self._pv_total_item()
        return result

    def present_values(self) -> Dict[str, TelemetryValue]:
        return {k: v for k, v in self.values.items() if v.present}

    def value_of(self, parameter_name: str) -> Optional[float]:
        """Единый доступ к значению параметра; None — отсутствует (не 0.0)."""
        value = self.values.get(parameter_name)
        return value.normalized_value if value is not None else None

    # Явные accessors для новых реальных параметров (этап 24).
    @property
    def pv1_power(self) -> Optional[float]:
        return self.value_of("pv1_power")

    @property
    def pv2_power(self) -> Optional[float]:
        return self.value_of("pv2_power")

    @property
    def pv3_power(self) -> Optional[float]:
        return self.value_of("pv3_power")

    @property
    def battery_voltage(self) -> Optional[float]:
        return self.value_of("battery_voltage")

    @property
    def battery_current(self) -> Optional[float]:
        return self.value_of("battery_current")

    @property
    def battery_power(self) -> Optional[float]:
        return self.value_of("battery_power")

    @property
    def temperature_90(self) -> Optional[float]:
        return self.value_of("dc_temperature")

    @property
    def temperature_91(self) -> Optional[float]:
        return self.value_of("ac_temperature")

    @property
    def provisional_parameters(self) -> list[str]:
        """Имена параметров с PROVISIONAL confidence — для UI-маркировки."""
        return sorted(
            name for name, value in self.values.items()
            if value.confidence == "provisional"
        )


class TelemetrySource(ABC):
    """Общий интерфейс источника телеметрии.

    Строго read-only: интерфейс намеренно НЕ содержит никаких write-методов.
    """

    @property
    @abstractmethod
    def source(self) -> DataSource:
        """Метка источника (demo_simulator / mock / deye_modbus)."""

    @abstractmethod
    def read(self) -> TelemetrySnapshot:
        """Прочитать один снимок. Ошибки источника не превращаются в нули."""

    @abstractmethod
    def close(self) -> None:
        """Закрыть соединение, если оно есть."""

    @property
    def connection_ok(self) -> bool:
        return False

    # Если источник сам пишет в Data Layer, gateway не должен дублировать запись.
    persists_itself: bool = False


__all__ = [
    "TelemetryValue",
    "TelemetrySnapshot",
    "TelemetrySource",
    "utc_now_iso",
]
