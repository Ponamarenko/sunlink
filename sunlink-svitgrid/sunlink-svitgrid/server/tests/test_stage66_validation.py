"""Stage 66 — валидация готовности к безопасной активации.

Локально, mock/fixtures, без физических запросов и записей.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest.mock import patch

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from domain.extended_register_map import production_allowed_registers  # noqa: E402
from services.deye_polling_service import DeyePollingService  # noqa: E402
from services.extended_queue import ExtendedJobQueue  # noqa: E402
from services import stage65_activation as activation  # noqa: E402
from services import stage66_validation as validation  # noqa: E402
from modbus.mock_fc03_transport import MockFc03Transport  # noqa: E402
from modbus.read_only_modbus_client import ReadOnlyModbusClient  # noqa: E402


class TestConflictDecisions(unittest.TestCase):
    def test_all_conflicts_have_verdict_and_source(self):
        allowed = {"RESOLVED_MODEL", "RESOLVED_FAMILY", "PARTIALLY_RESOLVED", "STILL_CONFLICT", "UNKNOWN"}
        self.assertEqual(len(validation.CONFLICT_DECISIONS), 7)
        for key, item in validation.CONFLICT_DECISIONS.items():
            self.assertIn(item["decision"], allowed, key)
            self.assertTrue(item["source"], key)
            self.assertTrue(item["reason"], key)

    def test_temperature_offset_is_algebraically_equal(self):
        item = validation.CONFLICT_DECISIONS["F_temperatures_90_91"]
        self.assertEqual(item["decision"], "RESOLVED_FAMILY")
        for raw in (0, 1000, 1410, 1424, 65535):
            self.assertAlmostEqual((raw - 1000) * 0.1, raw * 0.1 - 100, places=9)

    def test_grid_power_cannot_be_statically_resolved(self):
        item = validation.CONFLICT_DECISIONS["A_grid_power_169"]
        self.assertEqual(item["decision"], "STILL_CONFLICT")
        self.assertIn("coarse", item["reason"])

    def test_checklist_blocks_controls_and_tou(self):
        text = " ".join(validation.activation_checklist()).lower()
        self.assertIn("one group flag", text)
        self.assertIn("tou", text)
        self.assertIn("r/w", text)


class TestFlagsAndAllowlist(unittest.TestCase):
    def test_master_flag_never_includes_conflicts(self):
        jobs = activation.build_jobs({"SUNLINK_STAGE64_EXTENDED": "1"})
        # Stage 72: 18 одиночных заданий заменены 4 подтверждёнными блоками.
        self.assertEqual(len(jobs), 4)
        addresses = {j.address for j in jobs}
        self.assertEqual(addresses, {186, 108, 96, 70})
        self.assertFalse(addresses & set(activation.BLOCKED_ADDRESSES))
        allowed = set(production_allowed_registers())
        self.assertTrue(addresses <= allowed)
        for blocked in (90, 91, 169, 175, 178, 189, 190, 191, 194, 248, 256, 268, 312, 0x2730):
            self.assertNotIn(blocked, addresses)

    def test_independent_flags_and_defaults(self):
        self.assertEqual(activation.enabled_groups({}), ())
        self.assertEqual(activation.build_jobs({}), [])
        self.assertEqual(activation.build_jobs({"SUNLINK_TELEMETRY_PV": "1"})[0].group, "pv")
        # 150 исключён из подтверждённых блоков Stage 72.
        self.assertEqual(activation.build_jobs({"SUNLINK_TELEMETRY_GRID": "1"}), [])
        self.assertEqual(activation.build_jobs({"SUNLINK_TELEMETRY_LOAD": "1"}), [])

    def test_no_write_paths_in_stage66_source(self):
        path = os.path.join(SERVER_DIR, "services", "stage66_validation.py")
        text = open(path, encoding="utf-8").read()
        self.assertNotIn("FC06", text)
        self.assertNotIn("FC16", text)
        self.assertNotIn("write_register", text)
        self.assertNotIn("ModbusTcpClient", text)


class TestScheduler(unittest.TestCase):
    def test_timing_matches_jobs_per_cycle_four(self):
        timing = validation.scheduler_timing(jobs_per_cycle=4)
        self.assertEqual(timing["pv"], 90.0)
        self.assertEqual(timing["grid"], 30.0)
        self.assertEqual(timing["energy"], 60.0)
        self.assertEqual(timing["all"], 150.0)

    def test_old_two_jobs_cycle_was_slower(self):
        old = validation.scheduler_timing(jobs_per_cycle=2)
        self.assertEqual(old["pv"], 180.0)
        self.assertEqual(old["all"], 270.0)
        self.assertGreater(old["all"], validation.scheduler_timing(4)["all"])

    def test_attached_queue_uses_four_jobs_per_cycle(self):
        transport = MockFc03Transport({184: 94})
        transport.connected = True
        poller = DeyePollingService(ReadOnlyModbusClient(transport))
        try:
            self.assertTrue(activation.attach_to_poller(
                poller, {"SUNLINK_TELEMETRY_PV": "1", "SUNLINK_TELEMETRY_ENERGY": "1"}
            ))
            self.assertEqual(poller._extended_queue.jobs_per_cycle, 4)
            self.assertEqual(len(poller._extended_queue.jobs), 4)
        finally:
            poller.close()

    def test_soc_not_blocked_and_no_job_accumulation(self):
        transport = MockFc03Transport({184: 94})
        transport.connected = True
        poller = DeyePollingService(ReadOnlyModbusClient(transport))
        try:
            activation.attach_to_poller(poller, {"SUNLINK_TELEMETRY_PV": "1"})
            jobs_before = len(poller._extended_queue.jobs)
            activation.attach_to_poller(poller, {"SUNLINK_TELEMETRY_PV": "1"})
            self.assertEqual(len(poller._extended_queue.jobs), jobs_before)
            snap = poller.read()
            self.assertEqual(snap.value_of("battery_soc"), 94.0)
            soc = snap.values["battery_soc"]
            self.assertEqual(soc.origin, "active_poll")
            self.assertFalse(soc.carried_over)
        finally:
            poller.close()

    def test_timeout_does_not_fabricate_and_marks_stale(self):
        transport = MockFc03Transport({184: 94})
        transport.connected = True
        poller = DeyePollingService(ReadOnlyModbusClient(transport))
        try:
            activation.attach_to_poller(poller, {"SUNLINK_TELEMETRY_GRID": "1"})
            published = []
            poller.set_publisher(lambda s, st: published.append(
                __import__("services.telemetry_hub", fromlist=["TelemetryHub"]).TelemetryHub().publish(s, st)
            ))
            with patch.object(transport, "read_holding_registers", side_effect=TimeoutError("offline")):
                snap = poller.read()
            self.assertFalse(snap.connection_ok)
            self.assertTrue(published[-1].stale)
            self.assertIsNone(snap.value_of("grid_voltage_l1"))
        finally:
            poller.close()

    def test_queue_invariant_is_single_owner(self):
        queue = ExtendedJobQueue([], jobs_per_cycle=4)
        self.assertEqual(queue.jobs_per_cycle, 4)
        self.assertEqual(queue.next_jobs(), [])


if __name__ == "__main__":
    unittest.main()
