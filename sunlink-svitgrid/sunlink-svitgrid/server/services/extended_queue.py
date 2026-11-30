"""
Stage 42 — очередь дополнительных FC03-заданий для существующего poller.

Нет второго transport'а, второго poller'а и второго потока. Задания
выполняются последовательно внутри уже существующего цикла чтения.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from data_source_config import DataSourceConfig
from domain.extended_decoder import decode_extended
from domain.extended_register_map import EXTENDED_REGISTERS, production_allowed_registers
from domain.telemetry import TelemetryValue

if TYPE_CHECKING:
    from services.extended_polling import ExtendedPollingConfig


@dataclass(frozen=True)
class ReadJob:
    address: int
    count: int
    group: str
    priority: int
    data_type: str
    confidence: str
    production_eligible: bool
    max_retries: int = 1
    timeout_seconds: float = 3.0
    # Stage 72: блочное чтение нескольких регистров одним FC03.
    block_id: str = ""
    parameter_names: Tuple[str, ...] = ()

    @property
    def function_code(self) -> int:
        return 3  # FC03 — единственная разрешённая функция чтения

    @property
    def is_block(self) -> bool:
        return bool(self.block_id)


@dataclass
class JobStats:
    attempts: int = 0
    successes: int = 0
    failures: int = 0
    last_error: Optional[str] = None
    # Stage 72: диагностика без дополнительных Modbus-запросов.
    last_duration_ms: Optional[float] = None
    max_duration_ms: Optional[float] = None
    timeouts: int = 0
    last_success_monotonic: Optional[float] = None
    last_failure_monotonic: Optional[float] = None


PRIORITY = {
    "battery": 10,
    "pv": 20,
    "grid": 30,
    "load": 40,
    "inverter": 50,
    "energy": 60,
    "status": 70,
    "warnings": 80,
    "errors": 90,
    "system": 100,
}


def build_extended_jobs(config: "ExtendedPollingConfig") -> List[ReadJob]:
    """Строит allowlist только из production_allowed регистров.

    Произвольные адреса из env или кода не попадают в очередь автоматически —
    для нового регистра требуется явное изменение `production_allowed`.
    """
    allowed = production_allowed_registers()
    if not config.enabled:
        return []
    addresses = config.resolve_addresses()
    jobs: List[ReadJob] = []
    for address in addresses:
        reg = allowed.get(address)
        if reg is None:
            continue
        jobs.append(ReadJob(
            address=address,
            count=reg.register_count,
            group=reg.group,
            priority=PRIORITY.get(reg.group, 999),
            data_type=reg.data_type,
            confidence=reg.confidence,
            production_eligible=True,
            timeout_seconds=3.0,
        ))
    jobs.sort(key=lambda job: (job.priority, job.address))
    return jobs


@dataclass
class ExtendedCycleResult:
    values: Dict[str, TelemetryValue] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    executed: List[int] = field(default_factory=list)


class ExtendedJobQueue:
    """Round-robin очередь, безопасная для одного transport'а."""

    def __init__(
        self,
        jobs: List[ReadJob],
        max_block: int = 8,
        jobs_per_cycle: int = 2,
        error_cooldown_seconds: Optional[float] = None,
    ) -> None:
        if max_block < 1 or max_block > 8:
            raise ValueError("max block must be 1..8")
        self.jobs = jobs
        self.max_block = max_block
        self.jobs_per_cycle = max(1, jobs_per_cycle)
        self.cursor = 0
        self._lock = threading.RLock()
        if error_cooldown_seconds is None:
            error_cooldown_seconds = float(
                os.getenv("SUNLINK_EXTENDED_ERROR_COOLDOWN", "90")
            )
        self.error_cooldown_seconds = max(0.0, error_cooldown_seconds)
        self.stats: Dict[int, JobStats] = {job.address: JobStats() for job in jobs}

    def extend(self, jobs: List[ReadJob]) -> None:
        """Добавить задания в ТОТ ЖЕ poller, без нового transport/poller."""
        with self._lock:
            for job in jobs:
                if any(existing.address == job.address for existing in self.jobs):
                    continue
                self.jobs.append(job)
                self.stats[job.address] = JobStats()

    def _in_cooldown(self, job: ReadJob, now: float) -> bool:
        if self.error_cooldown_seconds <= 0:
            return False
        stat = self.stats.get(job.address)
        if stat is None or stat.last_failure_monotonic is None:
            return False
        return now - stat.last_failure_monotonic < self.error_cooldown_seconds

    def next_jobs(self, now: Optional[float] = None) -> List[ReadJob]:
        """Round-robin без немедленного повтора недавно упавшего задания."""
        with self._lock:
            if not self.jobs:
                return []
            current = time.monotonic() if now is None else now
            selected: List[ReadJob] = []
            for _ in range(len(self.jobs)):
                job = self.jobs[self.cursor % len(self.jobs)]
                self.cursor = (self.cursor + 1) % len(self.jobs)
                if not self._in_cooldown(job, current):
                    selected.append(job)
                if len(selected) >= self.jobs_per_cycle:
                    break
            return selected

    def record_attempt(self, address: int) -> None:
        with self._lock:
            self.stats.setdefault(address, JobStats()).attempts += 1

    def record_success(self, address: int, duration_ms: float) -> None:
        with self._lock:
            stat = self.stats.setdefault(address, JobStats())
            stat.successes += 1
            stat.last_duration_ms = round(duration_ms, 3)
            stat.max_duration_ms = max(stat.max_duration_ms or 0.0, duration_ms)
            stat.last_success_monotonic = time.monotonic()
            stat.last_error = None

    def record_failure(self, address: int, error: str, duration_ms: float) -> None:
        with self._lock:
            stat = self.stats.setdefault(address, JobStats())
            stat.failures += 1
            stat.last_error = error
            stat.last_duration_ms = round(duration_ms, 3)
            stat.max_duration_ms = max(stat.max_duration_ms or 0.0, duration_ms)
            stat.last_failure_monotonic = time.monotonic()
            if "timeout" in error.lower():
                stat.timeouts += 1

    def stats_snapshot(self) -> Dict[int, Dict[str, object]]:
        """Потокобезопасная копия метрик для диагностики REST/WS."""
        with self._lock:
            return {
                address: {
                    "attempts": s.attempts,
                    "successes": s.successes,
                    "failures": s.failures,
                    "timeouts": s.timeouts,
                    "last_error": s.last_error,
                    "last_duration_ms": s.last_duration_ms,
                    "max_duration_ms": s.max_duration_ms,
                    "cooldown_active": (
                        s.last_failure_monotonic is not None
                        and time.monotonic() - s.last_failure_monotonic
                        < self.error_cooldown_seconds
                    ),
                }
                for address, s in self.stats.items()
            }

    def validate_job(self, job: ReadJob) -> Optional[str]:
        if job.function_code != 3:
            return "only FC03 is allowed"
        if not job.production_eligible:
            return "job is not production eligible"
        if job.count < 1 or job.count > self.max_block:
            return f"invalid register count {job.count}"
        if job.address not in production_allowed_registers():
            return "address is not in production allowlist"
        return None

    def _decode_block(
        self, job: ReadJob, registers: List[int], timestamp: str
    ) -> tuple[Dict[str, TelemetryValue], List[str]]:
        """Один FC03-ответ → несколько TelemetryValue по каталогу Stage 64."""
        by_name = {reg.name: reg for reg in EXTENDED_REGISTERS.values()}
        values: Dict[str, TelemetryValue] = {}
        errors: List[str] = []
        for name in job.parameter_names:
            reg = by_name.get(name)
            if reg is None:
                errors.append(f"block {job.block_id}: unknown parameter {name}")
                continue
            offset = reg.address - job.address
            if offset < 0 or offset + reg.register_count > len(registers):
                errors.append(f"block {job.block_id}: missing words for {name}")
                continue
            words = registers[offset:offset + reg.register_count]
            decoded = decode_extended(reg.address, words)
            if not decoded.ok:
                errors.append(f"reg {reg.address}: {decoded.error}")
                continue
            values[name] = TelemetryValue(
                parameter_name=name,
                normalized_value=decoded.normalized,
                unit=decoded.unit,
                timestamp=timestamp,
                confidence=decoded.confidence.lower(),
                quality="valid",
                raw_value=decoded.raw,
                register_address=reg.address,
            )
        return values, errors

    def decode(self, job: ReadJob, registers: List[int], timestamp: str) -> tuple[Dict[str, TelemetryValue], List[str]]:
        if job.is_block:
            return self._decode_block(job, registers, timestamp)
        result = decode_extended(job.address, registers)
        if not result.ok:
            return {}, [f"reg {job.address}: {result.error}"]
        return {
            result.parameter: TelemetryValue(
                parameter_name=result.parameter,
                normalized_value=result.normalized,
                unit=result.unit,
                timestamp=timestamp,
                confidence=result.confidence.lower(),
                quality="valid",
                raw_value=result.raw,
                register_address=job.address,
            )
        }, []


__all__ = ["ReadJob", "JobStats", "ExtendedJobQueue", "build_extended_jobs", "PRIORITY"]
