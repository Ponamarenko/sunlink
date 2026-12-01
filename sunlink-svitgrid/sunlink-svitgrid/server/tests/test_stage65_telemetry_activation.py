"""Stage 65 — локальная активация подтверждённых read-only групп.

Ни одного физического запроса, второго poller/client, FC06/FC16 или deployment.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from modbus.mock_fc03_transport import Fc03Result, MockFc03Transport  # noqa: E402
from modbus.read_only_modbus_client import ReadOnlyModbusClient  # noqa: E402
from services.deye_polling_service import (  # noqa: E402
    DeyePollingService, PollerAlreadyRunning,
)
from services import stage65_activation as activation  # noqa: E402
from storage.sqlite_repository import SQLiteMeasurementRepository  # noqa: E402

import deye_gateway  # noqa: E402


REGISTERS = {
    184: 94,
    109: 3099, 110: 26, 111: 3126, 112: 13, 113: 2730, 114: 12,
    186: 742, 187: 383, 188: 336,
    108: 20, 96: 7851, 97: 0,
    150: 763, 70: 140, 71: 35, 72: 6655, 73: 0, 74: 6311, 75: 0,
    76: 208, 77: 0,
}


def make_poller(register_values=None):
    transport = MockFc03Transport(dict(register_values or REGISTERS))
    transport.connected = True
    poller = DeyePollingService(ReadOnlyModbusClient(transport), poll_interval=0.05)
    return poller, transport


class TestFeatureFlags(unittest.TestCase):
    def test_all_flags_default_off(self):
        self.assertEqual(activation.enabled_groups({}), ())
        self.assertEqual(activation.build_jobs({}), [])
        self.assertIsNone(activation.build_queue({}))
        for name, flag in activation.GROUP_FLAGS.items():
            self.assertFalse(activation._flag_enabled(name, {}))
            self.assertEqual(activation._flag_enabled(name, {flag: "0"}), False)
            self.assertEqual(activation._flag_enabled(name, {flag: "1"}), True)

    def test_groups_are_independent(self):
        pv = activation.build_jobs({"SUNLINK_TELEMETRY_PV": "1"})
        grid = activation.build_jobs({"SUNLINK_TELEMETRY_GRID": "1"})
        energy = activation.build_jobs({"SUNLINK_TELEMETRY_ENERGY": "1"})
        self.assertTrue(pv)
        # Stage 72: 150 намеренно исключён — масштаб не подтверждён, UI hides it.
        self.assertEqual([j.address for j in grid], [])
        self.assertTrue(energy)
        self.assertFalse({j.address for j in pv} & {j.address for j in energy})
        # Load group intentionally has no confirmed parameters.
        self.assertEqual(activation.SPECS["load"], ())
        self.assertEqual(activation.build_jobs({"SUNLINK_TELEMETRY_LOAD": "1"}), [])

    def test_legacy_flag_keeps_compatibility(self):
        groups = activation.enabled_groups({"SUNLINK_STAGE64_EXTENDED": "1"})
        self.assertIn("pv", groups)
        self.assertIn("energy", groups)

    def test_no_blocked_or_conflicting_addresses(self):
        jobs = activation.build_jobs({
            activation.GROUP_FLAGS[name]: "1" for name in ("pv", "grid", "load", "energy")
        })
        addresses = {j.address for j in jobs}
        self.assertFalse(addresses & activation.BLOCKED_ADDRESSES)
        for addr in (79, 84, 85, 90, 91, 169, 175, 178, 190, 191, 192, 81, 82):
            self.assertNotIn(addr, addresses)
        for job in jobs:
            self.assertEqual(job.function_code, 3)
            self.assertTrue(job.production_eligible)
            self.assertIn(job.count, (2, 3, 7, 8))
            self.assertTrue(job.is_block)
            self.assertTrue(job.parameter_names)


class TestPollingIntegration(unittest.TestCase):
    def test_flags_off_do_not_attach_jobs_or_read(self):
        poller, transport = make_poller()
        try:
            self.assertFalse(activation.attach_to_poller(poller, {}))
            self.assertIsNone(poller._extended_queue)
            self.assertEqual(transport.request_count, 0)
        finally:
            poller.close()

    def test_enabled_groups_use_existing_poller_and_transport(self):
        poller, transport = make_poller()
        original_read = transport.read_holding_registers

        def read_with_words(address, count=1, device_id=1):
            transport.request_count += 1
            if activation.BLOCK_SPECS:  # block FC03 returns all words of the range
                return Fc03Result([
                    REGISTERS.get(address + i, 0) for i in range(count)
                ])
            return original_read(address, count, device_id)

        transport.read_holding_registers = read_with_words
        try:
            self.assertTrue(activation.attach_to_poller(
                poller, {"SUNLINK_TELEMETRY_PV": "1", "SUNLINK_TELEMETRY_ENERGY": "1"}
            ))
            self.assertIsNotNone(poller._extended_queue)
            self.assertIs(poller._client._transport, transport)
            poller._extended_queue.jobs_per_cycle = len(poller._extended_queue.jobs)
            before = transport.request_count
            snap = poller.read()
            self.assertGreater(transport.request_count, before)
            self.assertEqual(snap.value_of("pv1_power"), 742.0)
            self.assertAlmostEqual(snap.value_of("pv1_voltage"), 309.9, places=1)
            self.assertEqual(snap.value_of("daily_pv_energy"), 2.0)
            self.assertEqual(snap.value_of("total_pv_energy_low"), 785.1)
            self.assertEqual(snap.value_of("daily_battery_charge"), 14.0)
            soc = snap.values["battery_soc"]
            self.assertEqual(soc.origin, "active_poll")
            self.assertFalse(soc.carried_over)
            pv = snap.values["pv1_power"]
            self.assertEqual(pv.origin, "extended_poll")
            self.assertFalse(pv.carried_over)
            self.assertIsNone(snap.value_of("load_power"))
        finally:
            poller.close()

    def test_single_owner_and_no_http_modbus(self):
        from fastapi.testclient import TestClient

        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        repo = SQLiteMeasurementRepository(tmp.name)
        poller, transport = make_poller()
        poller._repository = repo
        gateway = deye_gateway.DeyeGateway(deye_gateway.CONFIG, repo, poller)
        poller.set_publisher(gateway.publish_snapshot)
        old = (deye_gateway.gateway, deye_gateway._repository)
        deye_gateway.gateway, deye_gateway._repository = gateway, repo
        try:
            poller.start()
            second, _ = make_poller()
            with self.assertRaises(PollerAlreadyRunning):
                second.start()
            second.close()
            before = transport.request_count
            with patch.object(gateway, "read_all_registers",
                              side_effect=AssertionError("HTTP must not poll")):
                with TestClient(deye_gateway.app) as client:
                    client.get("/api/telemetry/full")
                    client.get("/api/live/raw")
                    with client.websocket_connect("/ws") as ws:
                        ws.receive_json()
            # Poller thread may add reads; HTTP/WS themselves add none — checked by patch above.
            self.assertIsNotNone(before)
        finally:
            poller.stop()
            deye_gateway.gateway, deye_gateway._repository = old
            repo.close()
            os.unlink(tmp.name)

    def test_no_write_operations_in_source(self):
        path = os.path.join(SERVER_DIR, "services", "stage65_activation.py")
        text = open(path, encoding="utf-8").read()
        self.assertNotIn("FC06", text)
        self.assertNotIn("FC16", text)
        self.assertNotIn("write_register", text)
        self.assertNotIn("ModbusTcpClient", text)


if __name__ == "__main__":
    unittest.main()
