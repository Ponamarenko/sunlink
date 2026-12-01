"""Stage 72 — блочный FC03 внутри единственного DeyePollingService.

Только mock/fixtures. Никаких физических запросов, второго poller или записей.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from modbus.mock_fc03_transport import Fc03Result, MockFc03Transport  # noqa: E402
from modbus.read_only_modbus_client import ReadOnlyModbusClient  # noqa: E402
from services import stage65_activation as activation  # noqa: E402
from services.deye_polling_service import (  # noqa: E402
    DeyePollingService, PollerAlreadyRunning,
)
from storage.sqlite_repository import SQLiteMeasurementRepository  # noqa: E402

import deye_gateway  # noqa: E402


REGISTERS = {
    184: 94,
    186: 742, 187: 383, 188: 336,
    109: 3099, 110: 26, 111: 3126, 112: 13, 113: 2730, 114: 12, 108: 20,
    96: 7851, 97: 0,
    70: 140, 71: 35, 72: 6655, 73: 0, 74: 6311, 75: 0, 76: 208, 77: 0,
}
# Production Stage 73 flags: battery requires a separate opt-in (Stage 74).
FLAGS = {
    activation.GROUP_FLAGS[name]: "1"
    for name in ("pv", "grid", "load", "energy")
}


class BlockTransport(MockFc03Transport):
    """FC03, который возвращает все слова запрошенного диапазона."""

    def __init__(self, registers=None, fail_addresses=None):
        super().__init__(dict(registers or REGISTERS))
        self.connected = True
        self.fail_addresses = set(fail_addresses or ())
        self.calls = []

    def read_holding_registers(self, address, count=1, device_id=1):
        self.calls.append((address, count, device_id))
        self.request_count += 1
        if not self.connected:
            raise __import__(
                "modbus.mock_fc03_transport", fromlist=["Fc03ConnectionRefused"]
            ).Fc03ConnectionRefused("offline")
        if address in self.fail_addresses:
            raise __import__(
                "modbus.mock_fc03_transport", fromlist=["Fc03Timeout"]
            ).Fc03Timeout("mock timeout")
        return Fc03Result([self.registers.get(address + i, 0) for i in range(count)])


def make_poller(transport=None, flags=None):
    transport = transport or BlockTransport()
    poller = DeyePollingService(ReadOnlyModbusClient(transport))
    activation.attach_to_poller(poller, flags if flags is not None else FLAGS)
    return poller, transport


class _GatewayFixture:
    def __init__(self, transport=None):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.db_path = tmp.name
        self.repo = SQLiteMeasurementRepository(self.db_path)
        self.transport = transport or BlockTransport()
        self.poller, self.transport = make_poller(self.transport)
        self.poller._repository = self.repo
        self.gateway = deye_gateway.DeyeGateway(deye_gateway.CONFIG, self.repo, self.poller)
        self.poller.set_publisher(self.gateway.publish_snapshot)
        self.old = (deye_gateway.gateway, deye_gateway._repository)
        deye_gateway.gateway, deye_gateway._repository = self.gateway, self.repo

    def close(self):
        deye_gateway.gateway, deye_gateway._repository = self.old
        self.repo.close()
        os.unlink(self.db_path)


class TestBlockShape(unittest.TestCase):
    def test_four_confirmed_blocks(self):
        jobs = activation.build_jobs(FLAGS)
        self.assertEqual(len(jobs), 4)
        self.assertEqual(
            [(j.address, j.count) for j in jobs],
            [(186, 3), (108, 7), (96, 2), (70, 8)],
        )
        self.assertEqual(
            [j.block_id for j in jobs],
            ["pv_power", "pv_analog", "pv_total", "energy"],
        )
        self.assertEqual(sum(1 for j in jobs if j.group == "pv"), 3)
        self.assertEqual(sum(1 for j in jobs if j.group == "energy"), 1)
        for job in jobs:
            self.assertTrue(job.is_block)
            self.assertTrue(job.parameter_names)
            self.assertEqual(job.function_code, 3)
            self.assertTrue(job.production_eligible)
            self.assertLessEqual(job.count, 8)
            self.assertNotIn(job.address, activation.BLOCKED_ADDRESSES)
            self.assertEqual(job.max_retries, 0)
        self.assertNotIn(150, [j.address for j in jobs])

    def test_no_more_than_four_jobs_per_cycle(self):
        poller, transport = make_poller()
        try:
            queue = poller._extended_queue
            self.assertEqual(queue.jobs_per_cycle, 4)
            self.assertEqual(len(queue.next_jobs()), 4)
            poller.read()
            self.assertEqual(transport.request_count, 5)  # 4 blocks + SOC
        finally:
            poller.close()

    def test_soc_still_served_by_single_owner(self):
        poller, _ = make_poller()
        poller.start()
        try:
            second, _ = make_poller()
            with self.assertRaises(PollerAlreadyRunning):
                second.start()
            second.close()
            self.assertTrue(poller.is_running())
        finally:
            poller.stop()


class TestBlockDecodingAndErrors(unittest.TestCase):
    def test_successful_block_updates_only_its_fields(self):
        poller, _ = make_poller()
        try:
            snap = poller.read()
            self.assertEqual(snap.value_of("pv1_power"), 742.0)
            self.assertAlmostEqual(snap.value_of("pv1_voltage"), 309.9, places=1)
            self.assertEqual(snap.value_of("daily_pv_energy"), 2.0)
            self.assertEqual(snap.value_of("total_pv_energy_low"), 785.1)
            self.assertEqual(snap.value_of("daily_battery_charge"), 14.0)
            self.assertIsNone(snap.value_of("grid_voltage_l1"))
            self.assertEqual(snap.values["battery_soc"].origin, "active_poll")
            self.assertEqual(snap.values["pv1_power"].origin, "extended_poll")
            self.assertFalse(snap.values["pv1_power"].carried_over)
        finally:
            poller.close()

    def test_one_block_error_does_not_stop_others_and_keeps_last_values(self):
        transport = BlockTransport(fail_addresses={70})
        poller, _ = make_poller(transport)
        try:
            first = poller.read()
            self.assertEqual(first.value_of("pv1_power"), 742.0)
            queue = poller._extended_queue
            queue.stats[70].last_failure_monotonic = None  # simulate cooldown expiry
            transport.fail_addresses = set()
            second = poller.read()

            queue.stats[70].last_failure_monotonic = None
            transport.fail_addresses = {70}
            third = poller.read()
            self.assertEqual(third.value_of("pv1_power"), 742.0)
            self.assertEqual(third.value_of("daily_battery_charge"), 14.0)
            charge = third.values["daily_battery_charge"]
            self.assertTrue(charge.carried_over)
            self.assertEqual(charge.last_updated, second.values["daily_battery_charge"].last_updated)
            self.assertIsNotNone(third.error)
            self.assertIn("70", third.error)
            self.assertEqual(third.values["pv1_power"].normalized_value, 742.0)
        finally:
            poller.close()

    def test_timeout_does_not_erase_previous_values(self):
        transport = BlockTransport()
        poller, _ = make_poller(transport)
        try:
            good = poller.read()
            transport.connected = False
            failed = poller.read()
            for name in ("pv1_power", "pv2_power", "pv1_voltage", "total_pv_energy_low",
                         "daily_battery_charge", "daily_grid_import"):
                self.assertIsNotNone(failed.values[name].normalized_value)
                self.assertEqual(
                    failed.values[name].normalized_value, good.values[name].normalized_value
                )
                self.assertTrue(failed.values[name].carried_over)
                self.assertEqual(failed.values[name].last_updated, good.values[name].last_updated)
            self.assertFalse(failed.connection_ok)
        finally:
            poller.close()

    def test_failed_block_is_not_retried_immediately(self):
        transport = BlockTransport(fail_addresses={70})
        poller, _ = make_poller(transport)
        try:
            queue = poller._extended_queue
            queue.error_cooldown_seconds = 60.0
            poller.read()
            stats = queue.stats_snapshot()
            self.assertGreater(stats[70]["failures"], 0)
            selected = [j.address for j in queue.next_jobs()]
            self.assertNotIn(70, selected)
            self.assertIn(186, selected)
            # Имитация истечения cooldown без реального ожидания.
            queue.stats[70].last_failure_monotonic = time.monotonic() - 61
            self.assertIn(70, [j.address for j in queue.next_jobs()])
        finally:
            poller.close()

    def test_successful_neighbour_does_not_refresh_failed_field(self):
        transport = BlockTransport()
        poller, _ = make_poller(transport)
        try:
            good = poller.read()
            transport.fail_addresses = {108}
            queue = poller._extended_queue
            queue.error_cooldown_seconds = 60.0
            snap = poller.read()
            self.assertEqual(snap.values["pv1_power"].origin, "extended_poll")
            self.assertTrue(snap.values["pv1_voltage"].carried_over)
            self.assertEqual(
                snap.values["pv1_voltage"].last_updated,
                good.values["pv1_voltage"].last_updated,
            )
            self.assertLess(snap.values["pv1_voltage"].last_updated, snap.timestamp)
        finally:
            poller.close()

    def test_diagnostics_exposes_block_duration_and_cycle_metrics(self):
        poller, _ = make_poller()
        try:
            poller.read()
            status = poller.get_status()
            blocks = status["extended_polling"]["blocks"]
            self.assertEqual(set(blocks), {70, 96, 108, 186})
            self.assertGreaterEqual(blocks[186]["successes"], 1)
            self.assertIsNotNone(blocks[186]["last_duration_ms"])
            self.assertEqual(status["last_success"], poller.get_status()["last_success"])
            self.assertIsNotNone(status["last_cycle_ms"])
        finally:
            poller.close()


class TestRestWsParity(unittest.TestCase):
    def test_rest_status_and_quality_expose_diagnostics(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            fixture.poller.read()
            with TestClient(deye_gateway.app) as client:
                status = client.get("/status").json()
                quality = client.get("/api/telemetry/quality").json()
            for key in ("last_cycle_ms", "cycles", "failed_cycles", "error_count"):
                self.assertIn(key, status)
                self.assertIn(key, quality)
            self.assertIn("blocks", quality["extended_polling"])
        finally:
            fixture.close()

    def test_rest_and_ws_share_one_snapshot(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            fixture.poller.read()
            with TestClient(deye_gateway.app) as client:
                full = client.get("/api/telemetry/full").json()
                with client.websocket_connect("/ws") as ws:
                    frame = ws.receive_json()
            self.assertEqual(frame["sequence"], full["sequence"])
            self.assertEqual(
                frame["data"]["pv1_power"]["normalized_value"],
                full["categories"]["pv"]["pv1_power"]["normalized_value"],
            )
            self.assertIn("battery_soc", frame["status"]["updated_fields"])
            self.assertIn("pv1_power", frame["status"]["updated_fields"])
            self.assertFalse(frame["status"]["stale"])
        finally:
            fixture.close()

    def test_multiple_ws_clients_do_not_add_modbus_reads(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            fixture.poller.read()
            before = fixture.transport.request_count
            with patch.object(
                fixture.gateway, "read_all_registers",
                side_effect=AssertionError("WS/REST must not read registers"),
            ):
                with TestClient(deye_gateway.app) as client:
                    with client.websocket_connect("/ws") as ws1:
                        with client.websocket_connect("/ws") as ws2:
                            f1 = ws1.receive_json()
                            f2 = ws2.receive_json()
                            self.assertEqual(f1["sequence"], f2["sequence"])
            self.assertEqual(fixture.transport.request_count, before)
        finally:
            fixture.close()


if __name__ == "__main__":
    unittest.main()
