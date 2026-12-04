"""
SunLink — read-only control capability catalog and command boundary (Stage 93).

NO Modbus writes are implemented. This module models which commands *could*
ever be considered, documents their confidence level, and provides a strict
command gate with an EMPTY allowlist. It never imports or instantiates a
Modbus client — the single Modbus owner remains DeyePollingService.

Sources: docs/stages/stage62-parameter-catalog.json (111 parameters;
write registers 230/232/233 and TOU 248-279), docs/modbus-register-map.md,
docs/research/third-party-deye-mqtt-mcp-projects.md. A family map is NOT
model confirmation for SUN-12K-SG02LP1-EU-AM3.
"""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional

CONFIRMED_MODEL = "CONFIRMED_MODEL"
CONFIRMED_FAMILY = "CONFIRMED_FAMILY"
INDEPENDENT_SOURCE = "INDEPENDENT_SOURCE"
CONFLICT = "CONFLICT"
UNKNOWN = "UNKNOWN"

CONFIDENCE_LEVELS = (
    CONFIRMED_MODEL, CONFIRMED_FAMILY, INDEPENDENT_SOURCE, CONFLICT, UNKNOWN
)

# Registers that must never be written until physically verified on this model.
# FC06 = single register (0x06), FC16 = multiple registers (0x10) — target
# functions only; no caller in this repository may execute them.
FC06 = 0x06
FC16 = 0x10


class ControlRejected(Exception):
    """Raised for any unknown, unconfirmed or write attempt."""


@dataclass(frozen=True)
class ControlCapability:
    id: str
    name: str
    group: str
    register_address: int
    register_count: int
    fc: int
    data_type: str
    scale: float
    unit: str
    range_min: Optional[float]
    range_max: Optional[float]
    confidence: str
    source: str
    risk: str
    note: str

    def as_dict(self) -> Dict[str, object]:
        return {**asdict(self), "executable": False}


def _capability(
    id: str, name: str, group: str, address: int, count: int, fc: int,
    data_type: str, scale: float, unit: str, lower: Optional[float],
    upper: Optional[float], confidence: str, source: str, risk: str,
    note: str,
) -> ControlCapability:
    return ControlCapability(
        id, name, group, address, count, fc, data_type, scale, unit,
        lower, upper, confidence, source, risk, note,
    )


STAGE62_SOURCE = (
    "docs/stages/stage62-parameter-catalog.json (hass-deye-local 8658e860, MIT); "
    "docs/modbus-register-map.md; third-party-deye-mqtt-mcp-projects.md"
)
AM3_NOTE = "AM3 model confirmation absent — family map is not model proof"

CONTROL_CATALOG: List[ControlCapability] = [
    # Legacy config writes — CODE_ONLY in Stage 62, mapped to UNKNOWN in the matrix.
    _capability("config.max_solar_power_limit", "Обмеження PV потужності", "Config", 230, 1, FC06,
                "uint16", 1.0, "W", 0, 12000, UNKNOWN, STAGE62_SOURCE, "high",
                "Write register in legacy gateway (FC06); permanently forbidden. " + AM3_NOTE),
    _capability("config.max_charge_current", "Макс. струм заряду", "Config", 232, 1, FC06,
                "uint16", 1.0, "A", 0, 200, UNKNOWN, STAGE62_SOURCE, "high",
                "Write register in legacy gateway (FC06); forbidden. " + AM3_NOTE),
    _capability("config.max_discharge_current", "Макс. струм розряду", "Config", 233, 1, FC06,
                "uint16", 1.0, "A", 0, 200, UNKNOWN, STAGE62_SOURCE, "high",
                "Write register in legacy gateway (FC06); forbidden. " + AM3_NOTE),
    # TOU — conflicting map around 248-261, including SOC@256 vs power@256/SOC@268.
    _capability("tou.global_enable", "TOU: увімкнення", "TOU", 248, 1, FC06,
                "uint16", 1.0, "bitfield", 0, 255, CONFLICT, STAGE62_SOURCE, "high",
                "V118: bit0 on/off, bits1-7 weekdays; legacy: plain 0/1. " + AM3_NOTE),
    _capability("tou.time_1", "TOU: час слоту 1", "TOU", 250, 1, FC06,
                "uint16", 1.0, "HHMM", 0, 2359, CONFLICT, STAGE62_SOURCE, "medium",
                "Slots 250-255 HHMM; sources agree on block, AM3 unverified."),
    _capability("tou.power_1_or_soc_legacy", "TOU: потужність/SOC слоту 1", "TOU", 256, 1, FC06,
                "uint16", 1.0, "W or %", 0, 100, CONFLICT, STAGE62_SOURCE, "critical",
                "Legacy code says SOC_1; kbialek/V118/MarkLabs say Power_1 and SOC_1=268. "
                "±1 addressing cannot be reconciled. " + AM3_NOTE),
    _capability("tou.power_2_or_legacy", "TOU: потужність слоту 2", "TOU", 257, 1, FC06,
                "uint16", 1.0, "W", 0, 12000, CONFLICT, STAGE62_SOURCE, "critical",
                "Legacy index offset vs independent maps. " + AM3_NOTE),
    _capability("tou.power_3_or_grid_charge_legacy", "TOU: слот 3 / grid charge", "TOU", 258, 1, FC06,
                "uint16", 1.0, "W or flag", 0, 12000, CONFLICT, STAGE62_SOURCE, "critical",
                "Legacy calls grid_charge_1; V118 says power point 3. Semantics unverified."),
    _capability("tou.voltage_1", "TOU: напруга слоту 1", "TOU", 262, 1, FC06,
                "uint16", 0.01, "V", 0, 300, INDEPENDENT_SOURCE, STAGE62_SOURCE, "high",
                "Slots 262-267; documented but never read in this project. " + AM3_NOTE),
    _capability("tou.soc_1", "TOU: SOC слоту 1", "TOU", 268, 1, FC06,
                "uint16", 1.0, "%", 0, 100, INDEPENDENT_SOURCE, STAGE62_SOURCE, "high",
                "Slots 268-273; independent sources agree, legacy code used 256. " + AM3_NOTE),
    _capability("tou.enable_1", "TOU: увімкнення слоту 1", "TOU", 274, 1, FC06,
                "uint16", 1.0, "bitfield", 0, 255, INDEPENDENT_SOURCE, STAGE62_SOURCE, "high",
                "Slots 274-279; V118 bit0 grid, bit1 gen etc. Never read. " + AM3_NOTE),
]

# No command is approved for execution. This is the single source of truth
# for the command gate; adding an entry requires a documented AM3 proof.
CONTROL_ALLOWLIST: frozenset = frozenset()


class ControlService:
    """Read-only command boundary: describe, validate (reject), audit.

    Deliberately has no Modbus transport, no client and no write method.
    """

    def __init__(self, catalog=CONTROL_CATALOG, allowlist=CONTROL_ALLOWLIST) -> None:
        self._catalog = {cap.id: cap for cap in catalog}
        self._allowlist = frozenset(allowlist)
        self._audit: List[Dict[str, object]] = []
        self._lock = threading.Lock()

    def capabilities(self) -> List[Dict[str, object]]:
        return [cap.as_dict() for cap in self._catalog.values()]

    def confidence_counts(self) -> Dict[str, int]:
        return {level: sum(1 for c in self._catalog.values() if c.confidence == level)
                for level in CONFIDENCE_LEVELS}

    def capability(self, capability_id: str) -> Optional[ControlCapability]:
        return self._catalog.get(capability_id)

    def validate(self, capability_id: str, value: object = None) -> ControlCapability:
        """Strict gate: unknown / non-allowlisted / out-of-range -> rejected."""
        cap = self._catalog.get(capability_id)
        if cap is None:
            raise ControlRejected(f"unknown capability {capability_id!r}")
        if capability_id not in self._allowlist:
            raise ControlRejected(f"capability {capability_id!r} is not allowlisted")
        if value is not None:
            try:
                number = float(value)
            except (TypeError, ValueError) as exc:
                raise ControlRejected("value must be numeric") from exc
            if not number.is_finite():
                raise ControlRejected("value must be finite")
            if cap.range_min is not None and number < cap.range_min:
                raise ControlRejected("value below allowed range")
            if cap.range_max is not None and number > cap.range_max:
                raise ControlRejected("value above allowed range")
        return cap

    def execute(self, capability_id: str, value: object = None, initiator: str = "") -> None:
        """Always rejects: no FC06/FC16 implementation exists in SunLink."""
        self.record(initiator, capability_id, "rejected", "Modbus writes are disabled")
        raise ControlRejected("Modbus writes are disabled (no FC06/FC16 implementation)")

    def record(self, initiator: str, capability_id: str, result: str, detail: str = "") -> None:
        """Append-only in-memory audit; never touches Modbus or inverter state."""
        entry = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "initiator": str(initiator)[:64],
            "capability_id": str(capability_id)[:96],
            "result": str(result)[:32],
            "detail": str(detail)[:256],
        }
        with self._lock:
            self._audit.append(entry)
            if len(self._audit) > 200:
                del self._audit[:-200]

    def audit(self) -> List[Dict[str, object]]:
        with self._lock:
            return list(self._audit)


CONTROL_SERVICE = ControlService()

__all__ = [
    "ControlCapability", "ControlService", "ControlRejected", "CONTROL_CATALOG",
    "CONTROL_ALLOWLIST", "CONTROL_SERVICE", "CONFIDENCE_LEVELS", "FC06", "FC16",
]
