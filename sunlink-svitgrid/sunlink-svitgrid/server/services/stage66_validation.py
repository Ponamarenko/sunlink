"""
SunLink Stage 66 — валидация конфликтов и готовность к безопасной активации.

Только чистые функции и documented decisions. Никаких Modbus-запросов, новых
клиентов, poller'ов, writes или включения feature flags.
"""

from __future__ import annotations

from typing import Dict, Tuple

# Решения по конфликтам Stage 64/65. FORMULATION: decision + source + reason.
CONFLICT_DECISIONS: Dict[str, Dict[str, str]] = {
    "A_grid_power_169": {
        "decision": "STILL_CONFLICT",
        "source": "hass-deye-local@8658e860 models.py:689-711 (_single_phase_power_coarse); Stage62 catalog 169",
        "reason": "Source B detects coarse (×10) units at runtime from grid+inverter=load balance; no AM3-specific evidence. Static scale cannot be proven offline.",
    },
    "B_battery_power_current_190_191": {
        "decision": "PARTIALLY_RESOLVED",
        "source": "hass-deye-local@8658e860 models.py:714-729; Stage62 catalog 190/191",
        "reason": "Source B confirms signed 16-bit and an automatic coarse detection for current, but charge/discharge sign convention for AM3 remains unverified.",
    },
    "C_frequency_79_192": {
        "decision": "PARTIALLY_RESOLVED",
        "source": "hass-deye-local@8658e860 models.py:756 (grid 0x004F), :761 (load 0x00C0); user table A",
        "reason": "Two sources agree 79=grid, 192=load frequency; 192 is not production-allowed and Stage62 used it as grid, so no activation without approval.",
    },
    "D_load_energy_84_85": {
        "decision": "PARTIALLY_RESOLVED",
        "source": "hass-deye-local@8658e860 models.py:793-794; Stage62 catalog (rejected)",
        "reason": "Source B maps 84/85/86 as load energy; Stage62 rejected them for AM3. Not in production allowlist.",
    },
    "E_inverter_load_175_178": {
        "decision": "PARTIALLY_RESOLVED",
        "source": "hass-deye-local@8658e860 models.py:678-680 (0x00AF inverter, 0x00B2 load); user table A",
        "reason": "Semantics agree in two sources, but Stage62 catalog labels 175 as load; signedness for AM3 unconfirmed. Not activated.",
    },
    "F_temperatures_90_91": {
        "decision": "RESOLVED_FAMILY",
        "source": "hass-deye-local@8658e860 models.py:343-355 temperature(raw-1000)*0.1; Stage62 register_metadata.py offset=100",
        "reason": "(raw-1000)*0.1 == raw*0.1-100 — the two documented offsets are algebraically identical. Offline decoder is resolved; production allowlist still excludes 90/91.",
    },
    "G_status_194_189_182": {
        "decision": "STILL_CONFLICT",
        "source": "hass-deye-local@8658e860 models.py:800 (grid relay 0x00C2=194), Stage64 catalog 189/182",
        "reason": "Grid relay bit and battery status/temperature are different concepts; 189 has no value map and 182 had non-physical history. No activation.",
    },
}


STAGE65_GROUPS: Dict[str, Tuple[int, ...]] = {
    "pv": (109, 110, 111, 112, 113, 114, 186, 187, 188, 108, 96),
    "grid": (150,),
    "load": (),
    "energy": (70, 71, 72, 74, 76, 77),
}


def scheduler_timing(
    jobs_per_cycle: int = 4, poll_interval_seconds: float = 30.0
) -> Dict[str, float]:
    """Фактическое время полного цикла группы по логике ExtendedJobQueue."""
    if jobs_per_cycle < 1 or poll_interval_seconds <= 0:
        raise ValueError("invalid scheduler parameters")
    result = {}
    for group, addresses in STAGE65_GROUPS.items():
        cycles = (len(addresses) + jobs_per_cycle - 1) // jobs_per_cycle
        result[group] = cycles * poll_interval_seconds
    total = sum(len(a) for a in STAGE65_GROUPS.values())
    result["all"] = ((total + jobs_per_cycle - 1) // jobs_per_cycle) * poll_interval_seconds
    return result


def activation_checklist() -> Tuple[str, ...]:
    """Короткий контролируемый чек-лист перед включением любого флага."""
    return (
        "Confirm exact firmware and nameplate model SUN-12K-SG02LP1-EU-AM3",
        "Verify all addresses with an FC03 read-back against HMI (owner approval required)",
        "Confirm no second Modbus master/poller is running",
        "Enable ONE group flag only; keep all others OFF",
        "Watch last_success, last_error, stale_fields and carried_over after first cycle",
        "Compare decoded units/sign with inverter display before trusting UI",
        "Keep rollback plan: disable flag and restart controlled by owner",
        "Never enable TOU, BMS, battery-module or 52 R/W controls in this stage",
    )


__all__ = ["CONFLICT_DECISIONS", "STAGE65_GROUPS", "scheduler_timing", "activation_checklist"]
