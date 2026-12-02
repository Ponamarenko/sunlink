"""Stage 75 — battery voltage 183 через объединённый FC03 183-184.

Mock-only: без production, записей и второго Modbus-владельца.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from modbus.read_only_modbus_client import ReadOnlyModbusClient  # noqa: E402
from services import stage65_activation as activation  # noqa: E402
from services.deye_polling_service import DeyePollingService  # noqa: E402
from services.deye_polling_service import PollerAlreadyRunning  # noqa: E402
from storage.sqlite_repository import SQLiteMeasurementRepository  # noqa: E402
from tests.test_stage72_block_polling import BlockTransport, FLAGS  # noqa: E402
from tests.test_stage72_block_polling import REGISTERS as BASE_REGISTERS  # noqa: E402

import deye_gateway  # noqa: E402

REGISTERS = dict(BASE_REGISTERS)
REGISTERS[183] = 5322  # battery voltage, uint16 x0.01 -> 53.22 V


def make_poller(transport=None, flags=None, battery=False):
    transport = transport or BlockTransport(REGISTERS)
    poller = DeyePollingService(ReadOnlyModbusClient(transport))
    activation.attach_to_poller(poller, flags if flags is not None else FLAGS)
    poller.set_battery_voltage_enabled(battery)
    return poller, transport


class TestMergedActiveRead(unittest.TestCase):
    def test_merged_fc03_decodes_voltage_and_soc(self):
        poller, transport = make_poller(battery=True)
        try:
            snap = poller.read()
            self.assertAlmostEqual(snap.value_of("battery_voltage"), 53.22, places=2)
            self.assertEqual(snap.value_of("battery_soc"), 94.0)
            self.assertEqual(snap.values["battery_voltage"].origin, "active_poll_merged")
            self.assertEqual(snap.values["battery_soc"].origin, "active_poll")
            self.assertEqual(snap.values["battery_voltage"].unit, "V")
            self.assertEqual(snap.values["battery_soc"].unit, "%")
        finally:
            poller.close()

    def test_voltage_does_not_change_soc_value(self):
        registers = dict(REGISTERS)
        registers[183] = 0
        poller, _ = make_poller(BlockTransport(registers), battery=True)
        try:
            snap = poller.read()
            self.assertEqual(snap.value_of("battery_voltage"), 0.0)
            self.assertEqual(snap.value_of("battery_soc"), 94.0)
        finally:
            poller.close()

    def test_flag_off_keeps_voltage_absent_and_master_does_not_enable(self):
        poller, _ = make_poller(battery=False)
        try:
            snap = poller.read()
            self.assertNotIn("battery_voltage", snap.values)
            self.assertEqual(snap.value_of("battery_soc"), 94.0)
        finally:
            poller.close()
        self.assertFalse(activation.battery_voltage_enabled({}))
        self.assertFalse(activation.battery_voltage_enabled({"SUNLINK_STAGE64_EXTENDED": "1"}))

    def test_error_keeps_both_last_values_and_timestamps(self):
        transport = BlockTransport(REGISTERS)
        poller, _ = make_poller(transport, battery=True)
        try:
            good = poller.read()
            transport.fail_addresses = {183}
            failed = poller.read()
            for name in ("battery_voltage", "battery_soc"):
                self.assertIsNotNone(failed.values[name].normalized_value)
                self.assertEqual(
                    failed.values[name].normalized_value,
                    good.values[name].normalized_value,
                )
                self.assertEqual(failed.values[name].last_updated, good.values[name].last_updated)
                self.assertTrue(failed.values[name].carried_over)
            self.assertIn("183-184", failed.error)
        finally:
            poller.close()

    def test_partial_update_keeps_other_telemetry(self):
        transport = BlockTransport(REGISTERS)
        poller, _ = make_poller(transport, battery=True)
        try:
            good = poller.read()
            transport.fail_addresses = {70}
            partial = poller.read()
            for name in ("pv1_power", "pv2_power", "pv1_voltage", "total_pv_energy_low"):
                self.assertEqual(partial.values[name].normalized_value, good.values[name].normalized_value)
            self.assertEqual(partial.values["battery_soc"].normalized_value, 94.0)
            self.assertAlmostEqual(partial.values["battery_voltage"].normalized_value, 53.22, places=2)
        finally:
            poller.close()

    def test_four_blocks_schedule_unchanged_and_soc_read_once(self):
        jobs = activation.build_jobs(FLAGS)
        self.assertEqual(len(jobs), 4)
        self.assertEqual([j.address for j in jobs], [186, 108, 96, 70])
        poller, transport = make_poller(battery=True)
        try:
            self.assertEqual(poller._extended_queue.jobs_per_cycle, 4)
            poller.read()
            soc_calls = [c for c in transport.calls if c[0] == 184]
            merged = [c for c in transport.calls if c[0] == 183 and c[1] == 2]
            self.assertEqual(len(soc_calls), 0, "SOC must not be read separately")
            self.assertEqual(len(merged), 1, "183+184 must be one FC03 request")
        finally:
            poller.close()

    def test_single_modbus_owner(self):
        poller, transport = make_poller(battery=True)
        poller.start()
        try:
            self.assertIs(poller._client._transport, transport)
            other, _ = make_poller(battery=True)
            with self.assertRaises(PollerAlreadyRunning):
                other.start()
            other.close()
        finally:
            poller.stop()


class TestRestWs(unittest.TestCase):
    def test_snapshot_rest_ws_include_battery_voltage(self):
        from fastapi.testclient import TestClient

        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        repo = SQLiteMeasurementRepository(tmp.name)
        poller, _ = make_poller(BlockTransport(REGISTERS), battery=True)
        poller._repository = repo
        gateway = deye_gateway.DeyeGateway(deye_gateway.CONFIG, repo, poller)
        poller.set_publisher(gateway.publish_snapshot)
        old = (deye_gateway.gateway, deye_gateway._repository)
        deye_gateway.gateway, deye_gateway._repository = gateway, repo
        try:
            poller.read()
            with TestClient(deye_gateway.app) as client:
                full = client.get("/api/telemetry/full").json()
                raw = client.get("/api/live/raw").json()
                with client.websocket_connect("/ws") as ws:
                    frame = ws.receive_json()
            self.assertAlmostEqual(
                full["categories"]["battery"]["voltage"]["normalized_value"], 53.22, places=2
            )
            self.assertAlmostEqual(raw["battery_voltage"], 53.22, places=2)
            self.assertEqual(frame["sequence"], full["sequence"])
            self.assertAlmostEqual(
                frame["data"]["battery_voltage"]["normalized_value"], 53.22, places=2
            )
        finally:
            deye_gateway.gateway, deye_gateway._repository = old
            repo.close()
            os.unlink(tmp.name)


if __name__ == "__main__":
    unittest.main()
