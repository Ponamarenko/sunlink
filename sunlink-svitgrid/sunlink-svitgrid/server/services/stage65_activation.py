"""
SunLink Stage 65 — активация подтверждённых read-only групп телеметрии.

Только уже существующий DeyePollingService владеет Modbus. Модуль НЕ создаёт
_client, transport, poller или поток. Все флаги по умолчанию ВЫКЛЮЧЕНЫ.

Источник: stage64-parameter-catalog.json (CONFIRMED_MODEL/CONFIRMED_FAMILY,
без неразрешённых конфликтов). CONFLICT/UNKNOWN намеренно исключены.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Tuple

from domain.extended_register_map import production_allowed_registers
from services.extended_queue import ExtendedJobQueue, ReadJob

GROUP_FLAGS: Dict[str, str] = {
    "pv": "SUNLINK_TELEMETRY_PV",
    "grid": "SUNLINK_TELEMETRY_GRID",
    "load": "SUNLINK_TELEMETRY_LOAD",
    "energy": "SUNLINK_TELEMETRY_ENERGY",
    # Stage 74: отдельный флаг, по умолчанию ВЫКЛЮЧЕН. Не входит в legacy master.
    "battery": "SUNLINK_TELEMETRY_BATTERY",
}
LEGACY_FLAG = "SUNLINK_STAGE64_EXTENDED"
LEGACY_GROUPS = ("pv", "grid", "load", "energy")


@dataclass(frozen=True)
class BlockSpec:
    """Один FC03-блок вместо набора одиночных заданий."""

    block_id: str
    address: int
    count: int
    group: str
    parameters: tuple[str, ...]
    confidence: str


# Stage 72: только подтверждённые адреса из Stage 64/65/71. Регистр 150
# намеренно исключён: его масштаб не подтверждён и в UI он «Перевіряється».
BLOCK_SPECS: tuple[BlockSpec, ...] = (
    BlockSpec("pv_power", 186, 3, "pv", ("pv1_power", "pv2_power", "pv3_power"), "CONFIRMED_MODEL"),
    BlockSpec(
        "pv_analog", 108, 7, "pv",
        ("daily_pv_energy", "pv1_voltage", "pv1_current",
         "pv2_voltage", "pv2_current", "pv3_voltage", "pv3_current"),
        "CONFIRMED_FAMILY",
    ),
    BlockSpec("pv_total", 96, 2, "pv", ("total_pv_energy_low",), "CONFIRMED_FAMILY"),
    BlockSpec(
        "energy", 70, 8, "energy",
        ("daily_battery_charge", "daily_battery_discharge",
         "total_battery_charge_low", "total_battery_discharge_low",
         "daily_grid_import", "daily_grid_export"),
        "CONFIRMED_FAMILY",
    ),
    # Stage 75: battery voltage 183 НЕ отдельный блок. Он читается одним FC03
    # вместе с SOC 184 внутри активного цикла (см. DeyePollingService).
)


@dataclass(frozen=True)
class ParameterSpec:
    parameter: str
    address: int
    register_count: int
    unit: str
    confidence: str

    @property
    def function_code(self) -> int:
        return 3  # FC03 only


# Подтверждённые параметры. Load пустая: все кандидаты Load имеют CONFLICT
# или INDEPENDENT_SOURCE без дополнительного подтверждения (Stage 64 catalog).
SPECS: Dict[str, Tuple[ParameterSpec, ...]] = {
    "pv": (
        ParameterSpec("pv1_voltage", 109, 1, "V", "CONFIRMED_FAMILY"),
        ParameterSpec("pv1_current", 110, 1, "A", "CONFIRMED_FAMILY"),
        ParameterSpec("pv2_voltage", 111, 1, "V", "CONFIRMED_FAMILY"),
        ParameterSpec("pv2_current", 112, 1, "A", "CONFIRMED_FAMILY"),
        ParameterSpec("pv3_voltage", 113, 1, "V", "CONFIRMED_FAMILY"),
        ParameterSpec("pv3_current", 114, 1, "A", "CONFIRMED_FAMILY"),
        ParameterSpec("pv1_power", 186, 1, "W", "CONFIRMED_MODEL"),
        ParameterSpec("pv2_power", 187, 1, "W", "CONFIRMED_MODEL"),
        ParameterSpec("pv3_power", 188, 1, "W", "CONFIRMED_MODEL"),
        ParameterSpec("daily_pv_energy", 108, 1, "kWh", "CONFIRMED_FAMILY"),
        ParameterSpec("total_pv_energy_low", 96, 2, "kWh", "CONFIRMED_FAMILY"),
    ),
    "grid": (
        ParameterSpec("grid_voltage_l1", 150, 1, "V", "CONFIRMED_FAMILY"),
    ),
    "load": (),
    "energy": (
        ParameterSpec("daily_battery_charge", 70, 1, "kWh", "CONFIRMED_FAMILY"),
        ParameterSpec("daily_battery_discharge", 71, 1, "kWh", "CONFIRMED_FAMILY"),
        ParameterSpec("total_battery_charge_low", 72, 2, "kWh", "CONFIRMED_FAMILY"),
        ParameterSpec("total_battery_discharge_low", 74, 2, "kWh", "CONFIRMED_FAMILY"),
        ParameterSpec("daily_grid_import", 76, 1, "kWh", "CONFIRMED_FAMILY"),
        ParameterSpec("daily_grid_export", 77, 1, "kWh", "CONFIRMED_FAMILY"),
    ),
    # Battery voltage belongs to the merged active read 183-184, not to a block.
    "battery": (),
}

# Адреса, которые никогда не попадают в задания Stage 65.
BLOCKED_ADDRESSES = frozenset({
    79, 84, 85, 90, 91, 151, 169, 175, 178, 182, 189, 190, 191, 192,
    81, 82, 97, 103, 104, 156, 157, 193, 312, 320,
})


def _flag_enabled(name: str, environ: Mapping[str, str]) -> bool:
    return environ.get(GROUP_FLAGS[name], "0").strip().lower() in ("1", "true", "yes")


def battery_voltage_enabled(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Stage 75: только прямой флаг; master flag не включает Battery Voltage."""
    return _flag_enabled("battery", environ if environ is not None else os.environ)


def enabled_groups(environ: Optional[Mapping[str, str]] = None) -> Tuple[str, ...]:
    env = environ if environ is not None else os.environ
    legacy = env.get(LEGACY_FLAG, "0").strip().lower() in ("1", "true", "yes")
    selected = tuple(
        name for name in GROUP_FLAGS
        if (legacy and name in LEGACY_GROUPS) or _flag_enabled(name, env)
    )
    return selected


def build_jobs(environ: Optional[Mapping[str, str]] = None) -> list[ReadJob]:
    """Четыре блочных FC03-задания вместо 18 одиночных.

    Каждый блок читается максимум за один цикл при jobs_per_cycle=4.
    Повторные попытки отключены: ошибка обрабатывается cooldown'ом очереди.
    """
    env = environ if environ is not None else os.environ
    allowed = production_allowed_registers()
    active = set(enabled_groups(env))
    jobs: list[ReadJob] = []
    for order, spec in enumerate(BLOCK_SPECS):
        if spec.group not in active:
            continue
        if spec.address in BLOCKED_ADDRESSES or spec.address not in allowed:
            continue
        register = allowed[spec.address]
        jobs.append(ReadJob(
            address=spec.address,
            count=spec.count,
            group=spec.group,
            priority=10 + order,
            data_type=register.data_type,
            confidence=spec.confidence,
            production_eligible=True,
            max_retries=0,  # один FC03 на блок; cooldown вместо immediate retry
            block_id=spec.block_id,
            parameter_names=spec.parameters,
        ))
    return jobs


def build_queue(environ: Optional[Mapping[str, str]] = None, jobs_per_cycle: int = 4) -> Optional[ExtendedJobQueue]:
    jobs = build_jobs(environ)
    if not jobs:
        return None
    queue = ExtendedJobQueue(jobs, jobs_per_cycle=jobs_per_cycle)
    queue.jobs_per_cycle = max(1, jobs_per_cycle)
    return queue


def attach_to_poller(poller, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Подключает задания к существующему poller; возвращает True если добавлено."""
    jobs = build_jobs(environ)
    if not jobs:
        return False
    poller.attach_more_jobs(jobs)
    return True


__all__ = [
    "GROUP_FLAGS", "LEGACY_FLAG", "LEGACY_GROUPS", "SPECS", "BLOCKED_ADDRESSES",
    "ParameterSpec", "BlockSpec", "BLOCK_SPECS",
    "battery_voltage_enabled", "enabled_groups", "build_jobs", "build_queue", "attach_to_poller",
]
