"""Stage 64 — локальная проверка подготовленного READ-ONLY расширения.

Никаких физических запросов, второго poller, FC06/FC16 или HA-зависимостей.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from domain.register_metadata import ACTIVE_POLL_REGISTERS  # noqa: E402
from services import stage64_groups  # noqa: E402

CATALOG = os.path.normpath(os.path.join(
    SERVER_DIR, "..", "..", "docs", "stages", "stage64-parameter-catalog.json"
))


def load_catalog():
    with open(CATALOG, encoding="utf-8") as handle:
        return json.load(handle)


class TestStage64Catalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load_catalog()
        cls.params = cls.doc["parameters"]

    def test_shape_and_counts(self):
        self.assertEqual(self.doc["schema_version"], 1)
        self.assertTrue(self.doc["canonical"])
        self.assertEqual(self.doc["model"], "Deye SUN-12K-SG02LP1-EU-AM3")
        self.assertEqual(self.doc["source_license"], "MIT")
        self.assertEqual(self.doc["source_commit"], "8658e8604b3f756348cd895e2a6cd429c6d060e0")
        self.assertEqual(self.doc["read_only_parameters"], 96)
        self.assertEqual(self.doc["inverter_parameters"], 57)
        self.assertEqual(self.doc["battery_module_parameters"], 39)
        self.assertEqual(self.doc["excluded_rw_controls"], 52)
        self.assertEqual(len(self.params), 96)
        self.assertEqual(len({p["id"] for p in self.params}), 96)
        self.assertEqual(
            sum(1 for p in self.params if p["category"] == "BatteryModule"), 39
        )
        self.assertEqual(
            sum(1 for p in self.params if p["category"] != "BatteryModule"), 57
        )

    def test_confidence_levels_are_from_the_strict_set(self):
        allowed = set(self.doc["confidence_levels"])
        self.assertEqual(allowed, {
            "CONFIRMED_MODEL", "CONFIRMED_FAMILY", "INDEPENDENT_SOURCE",
            "CODE_ONLY", "INFERRED", "CONFLICT", "UNKNOWN",
        })
        for param in self.params:
            self.assertIn(param["confidence"], allowed)
            self.assertIn(param["status"], {
                "Implemented", "Prepared / flag off", "Blocked / conflict",
                "Blocked / unconfirmed",
            })

    def test_soc_contradiction_is_resolved(self):
        soc = next(p for p in self.params if p["id"] == "battery_soc")
        self.assertEqual(soc["register_address"], 184)
        self.assertEqual(soc["confidence"], "CONFIRMED_MODEL")
        self.assertEqual(soc["transport"], "Ebyte TCP confirmed (reg 184)")
        self.assertEqual(soc["status"], "Implemented")
        self.assertEqual(set(ACTIVE_POLL_REGISTERS), {184})

    def test_conflicting_addresses_are_blocked(self):
        for addr in (79, 84, 85, 90, 91, 169, 175, 178, 182, 189, 190, 191, 192):
            matching = [p for p in self.params if p["register_address"] == addr]
            self.assertTrue(matching, f"address {addr} missing")
            for p in matching:
                self.assertEqual(p["confidence"], "CONFLICT", p["id"])
                self.assertIn("Blocked", p["status"])
        # 151 (grid L2) есть только в Stage 62, но отсутствует в карте Источника B.
        self.assertFalse(any(p["register_address"] == 151 for p in self.params))

    def test_battery_modules_are_unknown_and_blocked(self):
        modules = [p for p in self.params if p["category"] == "BatteryModule"]
        self.assertEqual(len(modules), 39)
        for p in modules:
            self.assertEqual(p["confidence"], "UNKNOWN")
            self.assertEqual(p["status"], "Blocked / unconfirmed")
            self.assertIn("UNKNOWN", p["transport"])

    def test_rw_controls_are_not_in_read_only_catalog(self):
        # Примеры адресов 52 R/W-элементов из models.py: 0x00D2, 0x00D3, 0x00E8,
        # 0x00F4, 0x0100, 0x0118. Ни одного в read-only каталоге.
        rw = {0x00D2, 0x00D3, 0x00E8, 0x00F4, 0x0100, 0x0118}
        for addr in rw:
            self.assertFalse(any(p["register_address"] == addr for p in self.params))


class TestFeatureFlagAndDecoders(unittest.TestCase):
    def test_flag_default_off_and_no_read_plan(self):
        self.assertFalse(stage64_groups.stage64_enabled({}))
        self.assertEqual(stage64_groups.build_read_plan({}), ())
        self.assertEqual(stage64_groups.active_group_names({}), ())

    def test_flag_on_does_not_enable_conflict_or_unknown_groups(self):
        env = {"SUNLINK_STAGE64_EXTENDED": "1"}
        names = stage64_groups.active_group_names(env)
        self.assertIn("pv_strings", names)
        self.assertIn("energy", names)
        self.assertNotIn("bms", names)
        self.assertNotIn("battery_modules", names)
        self.assertNotIn("grid_ct", names)
        plan = stage64_groups.build_read_plan(env)
        self.assertTrue(all(count in (1, 2) for _, count in plan))
        self.assertTrue(all(addr not in (184,) for addr, _ in plan))

    def test_only_fc03_and_no_second_owner_in_source(self):
        text = open(os.path.join(SERVER_DIR, "services", "stage64_groups.py"), encoding="utf-8").read()
        self.assertNotIn("ModbusTcpClient", text)
        self.assertNotIn("FC06", text)
        self.assertNotIn("FC16", text)
        self.assertNotIn("threading", text)
        for group in stage64_groups.GROUPS.values():
            self.assertEqual(group.function_code, 3)

    def test_signed_unsigned_and_word_order(self):
        unsigned = stage64_groups.ReadOnlyGroup("u", (1,), 16, False, 1.0, 0, "W", "LW_HW", "CONFIRMED_MODEL")
        signed = stage64_groups.ReadOnlyGroup("s", (2,), 16, True, 0.1, 0, "A", "LW_HW", "CONFIRMED_MODEL")
        dword = stage64_groups.ReadOnlyGroup("d", (3,), 32, False, 0.1, 0, "kWh", "LW_HW", "CONFIRMED_MODEL")
        self.assertEqual(stage64_groups.decode_group_words(unsigned, [65535]), 65535.0)
        self.assertAlmostEqual(stage64_groups.decode_group_words(signed, [0xFEA1]), -351 * 0.1, places=2)
        self.assertAlmostEqual(stage64_groups.decode_group_words(dword, [100, 1]), 6563.6, places=1)

        swapped = stage64_groups.ReadOnlyGroup("x", (4,), 32, False, 0.1, 0, "kWh", "HW_LW", "CONFIRMED_MODEL")
        self.assertNotEqual(
            stage64_groups.decode_group_words(swapped, [100, 1]),
            stage64_groups.decode_group_words(dword, [100, 1]),
        )

    def test_invalid_and_missing_data_never_becomes_zero(self):
        group = stage64_groups.GROUPS["battery"]
        self.assertIsNone(stage64_groups.decode_group_words(group, []))
        self.assertIsNone(stage64_groups.decode_group_words(group, [70000]))
        self.assertIsNone(stage64_groups.decode_group_words(group, [None]))


if __name__ == "__main__":
    unittest.main()
