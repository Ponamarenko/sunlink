"""
Stage 95 — AM3 read-only physical verification tooling.

Scope: FC03 (holding registers) only through an ALREADY EXISTING read-only
Modbus client owned by DeyePollingService. This module never creates a socket,
never instantiates a transport/client, never writes and never enumerates unit
IDs. It is disabled by default and can only be started by an explicit local
owner action.

Raw 16-bit words are recorded as-is. No scale, sign, unit or SOC/power
interpretation is applied — semantics remain unconfirmed until compared with
the inverter LCD (see docs/stages/stage94-am3-register-evidence.md).
"""

from __future__ import annotations

import csv
import io
import json
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

UNIT_ID_ALLOWLIST: Tuple[int, ...] = (1, 2, 3)  # standalone 1; parallel 01/02/03
ALLOWED_FUNCTIONS: Tuple[int, ...] = (3, 4)  # FC03 implemented; FC04 explicitly unsupported
MAX_REGISTERS_PER_READ = 8
MAX_REQUESTS_PER_SESSION = 24
MAX_LCD_OBSERVATIONS = 200

FC03 = 3
FC04 = 4

# Explicit, fixed read-only groups. Never derived from the full catalog, never
# expanded automatically. 248-279 is split into bounded FC03 blocks.
DIAGNOSTIC_GROUPS: Dict[str, Tuple[Tuple[int, int], ...]] = {
    "battery_current_limits": ((210, 2),),      # 210-211
    "legacy_config": ((230, 4),),                # 230-233
    "tou_all": ((248, 8), (256, 8), (264, 8), (272, 8)),  # 248-279
    "tou_power_256": ((256, 1),),
    "tou_soc_268": ((268, 1),),
}


class DiagnosticRejected(Exception):
    """Raised for any disabled, out-of-range or write-like request."""


@dataclass(frozen=True)
class LcdObservation:
    timestamp: str
    mode: str
    lcd_label: str
    lcd_value: str
    unit_id: int
    raw_value: Optional[int]
    address: Optional[int]
    conditions: str = ""


@dataclass(frozen=True)
class RawRead:
    timestamp: str
    unit_id: int
    group: str
    address: int
    count: int
    function: int
    raw_words: Tuple[int, ...] = ()
    transaction_id: Optional[int] = None
    request_hex: str = ""
    response_hex: str = ""
    error_class: str = ""
    error_detail: str = ""
    note: str = ""

    def as_dict(self) -> Dict[str, object]:
        return {**asdict(self), "raw_words": list(self.raw_words)}


class DiagnosticSession:
    """One explicit, bounded, serialised read-only session.

    `client` must be the existing ReadOnlyModbusClient (the single Modbus
    owner). `lock`, when given, must be the poller's cycle lock — it is held
    for each single read so no parallel request can be issued.
    """

    def __init__(
        self,
        client: object,
        lock: Optional[threading.Lock] = None,
        clock: Callable[[], str] = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    ) -> None:
        self._client = client
        self._lock = lock
        self._clock = clock
        self.enabled = False  # default OFF; explicit local action required
        self.owner_action = ""
        self.reads: List[RawRead] = []
        self.lcd: List[LcdObservation] = []
        self.requests = 0
        self.error_counts: Dict[str, int] = {
            "ok": 0, "timeout": 0, "disconnect": 0, "stale_reply": 0,
            "protocol_error": 0, "other_error": 0,
        }

    def enable(self, owner_action: str) -> None:
        """Explicit local opt-in; no remote/network activation path exists."""
        action = str(owner_action or "").strip()
        if not action or len(action) > 96:
            raise DiagnosticRejected("explicit local owner_action required")
        self.enabled = True
        self.owner_action = action

    def disable(self) -> None:
        self.enabled = False
        self.owner_action = ""

    def check_unit(self, unit_id: int, address: int = 184, count: int = 1) -> RawRead:
        """One explicit read on one allowlisted Unit ID (no enumeration)."""
        return self.read(unit_id, ((address, count),), group="unit-id-check")[0]

    def read(
        self,
        unit_id: int,
        blocks: Sequence[Tuple[int, int]],
        group: str = "custom",
        function: int = FC03,
    ) -> List[RawRead]:
        if not self.enabled:
            raise DiagnosticRejected("diagnostic mode is disabled")
        if unit_id not in UNIT_ID_ALLOWLIST:
            raise DiagnosticRejected(f"unit id {unit_id} is not allowlisted")
        if function not in ALLOWED_FUNCTIONS:
            raise DiagnosticRejected(f"function 0x{function:02X} is not a read function")
        if function == FC04:
            # This project's single owner is strictly FC03. Do not open a
            # second transport to "support" FC04 on the side.
            raise DiagnosticRejected("FC04 is not implemented by the single FC03 owner")
        if not blocks:
            raise DiagnosticRejected("no read blocks given")
        planned: List[Tuple[int, int]] = []
        for address, count in blocks:
            if not isinstance(address, int) or not 0 <= address <= 0xFFFF:
                raise DiagnosticRejected(f"address {address} out of range")
            if not isinstance(count, int) or not 1 <= count <= MAX_REGISTERS_PER_READ:
                raise DiagnosticRejected(f"count {count} exceeds {MAX_REGISTERS_PER_READ}")
            planned.append((address, count))
        if self.requests + len(planned) > MAX_REQUESTS_PER_SESSION:
            raise DiagnosticRejected("session request budget exhausted")

        results: List[RawRead] = []
        for address, count in planned:
            read = self._read_one(unit_id, group, address, count)
            self.reads.append(read)
            results.append(read)
        return results

    def read_group(self, unit_id: int, group: str) -> List[RawRead]:
        blocks = DIAGNOSTIC_GROUPS.get(group)
        if blocks is None:
            raise DiagnosticRejected(f"unknown diagnostic group {group!r}")
        return self.read(unit_id, blocks, group=group)

    def _read_one(self, unit_id: int, group: str, address: int, count: int) -> RawRead:
        base = dict(
            timestamp=self._clock(), unit_id=unit_id, group=group,
            address=address, count=count, function=FC03,
        )
        self.requests += 1
        if self._lock is not None:
            self._lock.acquire()
        try:
            response = self._client.read_with_details(address, count, unit_id)
            read = RawRead(
                **base,
                raw_words=tuple(int(v) for v in response.registers),
                transaction_id=getattr(response, "transaction_id", None),
                request_hex=getattr(response, "raw_request_hex", ""),
                response_hex=getattr(response, "raw_response_hex", ""),
                note="raw 16-bit words; no interpretation until LCD comparison",
            )
            self.error_counts["ok"] += 1
            return read
        except Exception as exc:  # classified, never converted to a value
            error_class, detail = classify_error(exc)
            self.error_counts[error_class] += 1
            return RawRead(
                **base, error_class=error_class, error_detail=detail[:256],
                note="no value recorded on error"
            )
        finally:
            if self._lock is not None:
                self._lock.release()

    def record_lcd(self, observation: LcdObservation) -> None:
        if len(self.lcd) >= MAX_LCD_OBSERVATIONS:
            raise DiagnosticRejected("LCD journal is full")
        if observation.unit_id not in UNIT_ID_ALLOWLIST:
            raise DiagnosticRejected("LCD observation unit id is not allowlisted")
        self.lcd.append(observation)

    def report(self) -> Dict[str, object]:
        """Comparison report: raw values, repeatability, stability, unit diffs."""
        by_address: Dict[int, List[int]] = {}
        by_unit: Dict[int, Dict[int, List[int]]] = {}
        for read in self.reads:
            if read.error_class or not read.raw_words:
                continue
            for offset, value in enumerate(read.raw_words):
                address = read.address + offset
                by_address.setdefault(address, []).append(value)
                by_unit.setdefault(read.unit_id, {}).setdefault(address, []).append(value)

        per_address = {}
        for address, values in sorted(by_address.items()):
            unique = sorted(set(values))
            per_address[str(address)] = {
                "samples": len(values),
                "unique": unique,
                "repeatable": len(unique) == 1,
                "stable": len(unique) == 1 and len(values) > 1,
                "note": "raw words only — semantics unconfirmed",
            }
        by_unit_out = {
            str(unit): {str(a): sorted(set(v)) for a, v in sorted(addrs.items())}
            for unit, addrs in sorted(by_unit.items())
        }
        differences = {}
        addresses = set(by_address)
        for unit, addrs in by_unit.items():
            differences[str(unit)] = sorted(set(addresses) - set(addrs))

        return {
            "enabled": self.enabled,
            "owner_action": self.owner_action,
            "unit_ids_checked": sorted({r.unit_id for r in self.reads}),
            "requests": self.requests,
            "error_counts": dict(self.error_counts),
            "raw_reads": [r.as_dict() for r in self.reads],
            "lcd_observations": [asdict(o) for o in self.lcd],
            "per_address": per_address,
            "by_unit_id": by_unit_out,
            "unit_id_differences": differences,
            "confidence": "RAW_ONLY — no register semantics confirmed",
        }

    def export_json(self) -> str:
        return json.dumps(self.report(), ensure_ascii=False, indent=2)

    def export_csv(self) -> str:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow([
            "timestamp", "unit_id", "group", "address", "count", "function",
            "raw_words", "transaction_id", "request_hex", "response_hex",
            "error_class", "error_detail", "note",
        ])
        for r in self.reads:
            writer.writerow([
                r.timestamp, r.unit_id, r.group, r.address, r.count, r.function,
                " ".join(str(v) for v in r.raw_words), r.transaction_id,
                r.request_hex, r.response_hex, r.error_class, r.error_detail, r.note,
            ])
        return out.getvalue()


def classify_error(exc: BaseException) -> Tuple[str, str]:
    """Separate timeout / disconnect / stale reply / protocol error explicitly."""
    name = type(exc).__name__
    detail = str(exc)
    lowered = f"{name} {detail}".lower()
    if "timeout" in lowered:
        return "timeout", detail
    if "disconnect" in lowered or "closed" in lowered:
        return "disconnect", detail
    if "stale" in lowered or "transaction id" in lowered or "byte count" in lowered:
        return "stale_reply", detail
    if "invalid" in lowered or "protocol" in lowered or "modbus" in lowered:
        return "protocol_error", detail
    return "other_error", detail


def session_from_json(payload: Dict[str, object], client: object) -> DiagnosticSession:
    """Restore a session for reporting/export only — no new Modbus client."""
    session = DiagnosticSession(client)
    session.enabled = bool(payload.get("enabled", False))
    session.owner_action = str(payload.get("owner_action", ""))
    session.requests = int(payload.get("requests", len(payload.get("raw_reads", []))))
    for key in session.error_counts:
        session.error_counts[key] = int(payload.get("error_counts", {}).get(key, 0))
    for item in payload.get("raw_reads", []):
        session.reads.append(RawRead(
            timestamp=str(item["timestamp"]), unit_id=int(item["unit_id"]),
            group=str(item["group"]), address=int(item["address"]),
            count=int(item["count"]), function=int(item["function"]),
            raw_words=tuple(int(v) for v in item.get("raw_words", [])),
            transaction_id=item.get("transaction_id"),
            request_hex=str(item.get("request_hex", "")),
            response_hex=str(item.get("response_hex", "")),
            error_class=str(item.get("error_class", "")),
            error_detail=str(item.get("error_detail", "")),
            note=str(item.get("note", "")),
        ))
    for item in payload.get("lcd_observations", []):
        session.lcd.append(LcdObservation(**item))
    return session


__all__ = [
    "DiagnosticSession", "DiagnosticRejected", "LcdObservation", "RawRead",
    "UNIT_ID_ALLOWLIST", "ALLOWED_FUNCTIONS", "DIAGNOSTIC_GROUPS",
    "MAX_REGISTERS_PER_READ", "MAX_REQUESTS_PER_SESSION", "FC03", "FC04",
    "classify_error", "session_from_json",
]
