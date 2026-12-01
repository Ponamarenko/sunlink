"""Stage 74 — безопасное расширение за счёт подтверждённого battery voltage.

Только mock/fixtures. Production и оборудование не затрагиваются.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from domain.extended_register_map import EXTENDED_REGISTERS  # noqa: E402
from modbus.read_only_modbus_client import ReadOnlyModbusClient  # noqa: E402
from services import stage65_activation as activation  # noqa: E402
from services.deye_polling_service import DeyePollingService  # noqa: E402
from storage.sqlite_repository import SQLiteMeasurementRepository  # noqa: E402
from tests.test_stage72_block_polling import BlockTransport, FLAGS  # noqa: E402

import deye_gateway  # noqa: E402


class TestRemainingCandidates(unittest.TestCase):
    def test_battery_flag_default_off_and_independent(self):
        self.assertFalse(activation._flag_enabled("battery", {}))
        self.assertEqual(activation.build_jobs({}), [])
        battery = activation.build_jobs({"SUNLINK_TELEMETRY_BATTERY": "1"})
        self.assertEqual(len(battery), 1)
        self.assertEqual(battery[0].address, 183)
        self.assertEqual(battery[0].count, 1)
        self.assertEqual(battery[0].block_id, "battery_voltage")
        self.assertEqual(battery[0].parameter_names, ("battery_voltage",))
        # Legacy master flag does not silently enable new Stage 74 group.
        self.assertNotIn(183, [j.address for j in activation.build_jobs(
            {"SUNLINK_STAGE64_EXTENDED": "1"}
        )])

    def test_battery_voltage_decode_is_confirmed_and_scaled(self):
        transport = BlockTransport({184: 94, 183: 5322})
        transport.connected = True
        poller = DeyePollingService(ReadOnlyModbusClient(transport))
        activation.attach_to_poller(poller, {"SUNLINK_TELEMETRY_BATTERY": "1"})
        try:
            snap = poller.read()
            item = snap.values["battery_voltage"]
            self.assertAlmostEqual(item.normalized_value, 53.22, places=2)
            self.assertEqual(item.unit, "V")
            self.assertEqual(item.confidence, "physically_verified")
            self.assertEqual(item.origin, "extended_poll")
            self.assertEqual(item.register_address, 183)
            self.assertFalse(item.carried_over)
        finally:
            poller.close()

    def test_existing_blocks_have_no_unused_confirmed_registers(self):
        by_name = {reg.name: reg for reg in EXTENDED_REGISTERS.values()}
        for spec in activation.BLOCK_SPECS:
            if spec.group == "battery":
                continue  # новый блок Stage 74 проверяется отдельно
            decoded_addresses = {by_name[name].address for name in spec.parameters}
            high_words = {
                reg.address for reg in EXTENDED_REGISTERS.values()
                if reg.register_count > 1 and reg.address != spec.address
            }
            for address in range(spec.address, spec.address + spec.count):
                if address in high_words:
                    continue
                self.assertIn(address, decoded_addresses, f"{spec.block_id}: hidden reg {address}")

    def test_battery_error_keeps_last_value_with_own_timestamp(self):
        transport = BlockTransport({184: 94, 183: 5322})
        transport.connected = True
        poller = DeyePollingService(ReadOnlyModbusClient(transport))
        activation.attach_to_poller(poller, {"SUNLINK_TELEMETRY_BATTERY": "1"})
        try:
            good = poller.read()
            transport.fail_addresses = {183}
            failed = poller.read()
            item = failed.values["battery_voltage"]
            self.assertEqual(item.normalized_value, good.values["battery_voltage"].normalized_value)
            self.assertEqual(item.last_updated, good.values["battery_voltage"].last_updated)
            self.assertTrue(item.carried_over)
            # SOC (184) continues to refresh, so overall connection stays OK;
            # the failed block is reported separately instead of masking data.
            self.assertTrue(failed.connection_ok)
            self.assertIsNotNone(failed.error)
            self.assertIn("183", failed.error)
        finally:
            poller.close()

    def test_rest_and_ws_agree_on_battery_voltage(self):
        from fastapi.testclient import TestClient

        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        repo = SQLiteMeasurementRepository(tmp.name)
        transport = BlockTransport({184: 94, 183: 5322})
        poller, _ = DeyePollingService(ReadOnlyModbusClient(transport)), transport
        activation.attach_to_poller(poller, {"SUNLINK_TELEMETRY_BATTERY": "1"})
        gateway = deye_gateway.DeyeGateway(deye_gateway.CONFIG, repo, poller)
        poller.set_publisher(gateway.publish_snapshot)
        old = (deye_gateway.gateway, deye_gateway._repository)
        deye_gateway.gateway, deye_gateway._repository = gateway, repo
        try:
            poller.read()
            with TestClient(deye_gateway.app) as client:
                full = client.get("/api/telemetry/full").json()
                with client.websocket_connect("/ws") as ws:
                    frame = ws.receive_json()
            rest_value = full["categories"]["battery"]["voltage"]["normalized_value"]
            self.assertAlmostEqual(rest_value, 53.22, places=2)
            self.assertEqual(frame["sequence"], full["sequence"])
            self.assertAlmostEqual(
                frame["data"]["battery_voltage"]["normalized_value"], rest_value, places=2
            )
        finally:
            deye_gateway.gateway, deye_gateway._repository = old
            repo.close()
            os.unlink(tmp.name)

    def test_no_new_blocked_addresses_in_stage74(self):
        jobs = activation.build_jobs({"SUNLINK_TELEMETRY_BATTERY": "1"})
        addresses = {j.address for j in jobs}
        for blocked in (90, 91, 169, 175, 178, 182, 189, 190, 191, 192, 248, 256, 312, 0x2730):
            self.assertNotIn(blocked, addresses)
        self.assertTrue(jobs[0].production_eligible)
        self.assertEqual(jobs[0].function_code, 3)


if __name__ == "__main__":
    unittest.main()
