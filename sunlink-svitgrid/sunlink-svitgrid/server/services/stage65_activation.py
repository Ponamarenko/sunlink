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
}
LEGACY_FLAG = "SUNLINK_STAGE64_EXTENDED"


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
}

# Адреса, которые никогда не попадают в задания Stage 65.
BLOCKED_ADDRESSES = frozenset({
    79, 84, 85, 90, 91, 151, 169, 175, 178, 182, 189, 190, 191, 192,
    81, 82, 97, 103, 104, 156, 157, 193, 312, 320,
})


def _flag_enabled(name: str, environ: Mapping[str, str]) -> bool:
    return environ.get(GROUP_FLAGS[name], "0").strip().lower() in ("1", "true", "yes")


def enabled_groups(environ: Optional[Mapping[str, str]] = None) -> Tuple[str, ...]:
    env = environ if environ is not None else os.environ
    legacy = env.get(LEGACY_FLAG, "0").strip().lower() in ("1", "true", "yes")
    return tuple(
        name for name in GROUP_FLAGS
        if legacy or _flag_enabled(name, env)
    ) if legacy or any(_flag_enabled(n, env) for n in GROUP_FLAGS) else ()


def build_jobs(environ: Optional[Mapping[str, str]] = None) -> list[ReadJob]:
    """ReadJob-ы только для разрешённых адресов; пусто при выключенных флагах."""
    env = environ if environ is not None else os.environ
    allowed = production_allowed_registers()
    jobs: list[ReadJob] = []
    for group in enabled_groups(env):
        for spec in SPECS[group]:
            if spec.address in BLOCKED_ADDRESSES or spec.address not in allowed:
                continue
            register = allowed[spec.address]
            jobs.append(ReadJob(
                address=spec.address,
                count=spec.register_count,
                group=group,
                priority=10 + spec.address,
                data_type=register.data_type,
                confidence=spec.confidence,
                production_eligible=True,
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
    "GROUP_FLAGS", "LEGACY_FLAG", "SPECS", "BLOCKED_ADDRESSES",
    "ParameterSpec", "enabled_groups", "build_jobs", "build_queue",
    "attach_to_poller",
]
