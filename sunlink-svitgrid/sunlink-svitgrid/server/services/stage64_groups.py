"""
SunLink Stage 64 — подготовка расширения READ-ONLY телеметрии.

Только описания групп и чистые функции декодирования. Ни одного Modbus-клиента,
poller'а или сетевого вызова. Feature flag по умолчанию ВЫКЛЮЧЕН: production
опрос остаётся `{184}` из Stage 62/63.

Источник адресов: stage64-parameter-catalog.json (сверен с hass-deye-local
@8658e860, MIT). Никакой код HA, UIHA или Bluetooth-транспорт не переносится.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence

FEATURE_FLAG = "SUNLINK_STAGE64_EXTENDED"
MODULE_BASE = 0x2730
MODULE_STRIDE = 0x26


@dataclass(frozen=True)
class ReadOnlyGroup:
    name: str
    addresses: tuple[int, ...]
    width_bits: int
    signed: bool
    scale: float
    offset_raw: float
    unit: str
    word_order: str
    confidence: str
    enabled_by_default: bool = False

    @property
    def register_count(self) -> int:
        return max(1, self.width_bits // 16)

    @property
    def function_code(self) -> int:
        return 3  # FC03, read-only


# Группы подготовлены, но НЕ подключены к активному опросу. CONFLICT/UNKNOWN
# намеренно исключены: для них требуется отдельное доказательство на AM3.
GROUPS: Dict[str, ReadOnlyGroup] = {
    "pv_strings": ReadOnlyGroup(
        "pv_strings", (109, 110, 111, 112, 113, 114, 186, 187, 188),
        16, False, 1.0, 0.0, "mixed", "LW_HW", "CONFIRMED_FAMILY",
    ),
    "grid_ct": ReadOnlyGroup(
        "grid_ct", (150, 164, 165, 169, 167, 168, 170, 171),
        16, True, 1.0, 0.0, "mixed", "LW_HW", "CONFLICT",
    ),
    "battery": ReadOnlyGroup(
        "battery", (182, 183, 184, 190, 191),
        16, True, 1.0, 0.0, "mixed", "LW_HW", "CONFLICT",
    ),
    "energy": ReadOnlyGroup(
        "energy", (70, 71, 72, 74, 76, 77, 78, 81, 84, 85, 96, 108),
        32, False, 0.1, 0.0, "kWh", "LW_HW", "CONFIRMED_FAMILY",
    ),
    "bms": ReadOnlyGroup(
        "bms", (312, 313, 314, 315, 316, 317, 318, 320),
        16, False, 1.0, 0.0, "mixed", "LW_HW", "UNKNOWN",
    ),
    "battery_modules": ReadOnlyGroup(
        "battery_modules", tuple(MODULE_BASE + 8 + n for n in range(16)),
        16, False, 0.1, 0.0, "mixed", "LW_HW", "UNKNOWN",
    ),
    "inverter_status": ReadOnlyGroup(
        "inverter_status", (59, 101, 103, 79, 192),
        16, False, 1.0, 0.0, "code", "LW_HW", "CONFLICT",
    ),
}


def stage64_enabled(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Expand only under explicit owner opt-in; default OFF."""
    env = environ if environ is not None else os.environ
    return env.get(FEATURE_FLAG, "0").strip().lower() in ("1", "true", "yes")


def active_group_names(environ: Optional[Mapping[str, str]] = None) -> tuple[str, ...]:
    if not stage64_enabled(environ):
        return ()
    # CONFLICT/UNKNOWN группы never auto-enable even with the flag set.
    return tuple(
        name for name, group in GROUPS.items()
        if not group.enabled_by_default and group.confidence in ("CONFIRMED_MODEL", "CONFIRMED_FAMILY")
    )


def build_read_plan(environ: Optional[Mapping[str, str]] = None) -> tuple[tuple[int, int], ...]:
    """(address, register_count) для уже существующего poller; пусто по умолчанию."""
    plan = []
    for name in active_group_names(environ):
        for address in GROUPS[name].addresses:
            plan.append((address, GROUPS[name].register_count))
    return tuple(plan)


def decode_group_words(group: ReadOnlyGroup, words: Sequence[int]) -> Optional[float]:
    """Чистый decoder: signed/unsigned, 16/32-bit, LW_HW. Never fabricates 0."""
    expected = group.register_count
    if len(words) != expected:
        return None
    try:
        if any(not 0 <= int(word) <= 0xFFFF for word in words):
            return None
        if group.word_order == "LW_HW":
            low, high = words[0], words[-1]
        else:
            high, low = words[0], words[-1]
        raw = int(low) + (int(high) << 16) if expected == 2 else int(low)
        if group.signed:
            bits = group.width_bits
            if raw >= (1 << (bits - 1)):
                raw -= 1 << bits
        return (raw - group.offset_raw) * group.scale
    except (TypeError, ValueError):
        return None


__all__ = [
    "FEATURE_FLAG", "GROUPS", "ReadOnlyGroup", "stage64_enabled",
    "active_group_names", "build_read_plan", "decode_group_words",
]
