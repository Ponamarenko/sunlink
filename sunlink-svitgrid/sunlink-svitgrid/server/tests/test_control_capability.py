"""Stage 93: read-only control capability catalog and command gate."""

import os
import sys
import unittest

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from fastapi.testclient import TestClient  # noqa: E402

import deye_gateway  # noqa: E402
from control_capability import (  # noqa: E402
    CONFIDENCE_LEVELS, CONTROL_ALLOWLIST, CONTROL_CATALOG, CONTROL_SERVICE,
    ControlRejected, ControlService,
)


class TestControlCapability(unittest.TestCase):
    def test_matrix_counts_and_no_model_confirmed_command(self):
        counts = CONTROL_SERVICE.confidence_counts()
        self.assertEqual(len(CONTROL_CATALOG), 11)
        self.assertEqual(counts["CONFIRMED_MODEL"], 0)
        self.assertEqual(counts["CONFIRMED_FAMILY"], 0)
        self.assertEqual(counts["INDEPENDENT_SOURCE"], 3)
        self.assertEqual(counts["CONFLICT"], 5)
        self.assertEqual(counts["UNKNOWN"], 3)
        self.assertEqual(set(counts), set(CONFIDENCE_LEVELS))

    def test_allowlist_is_empty_and_nothing_is_executable(self):
        self.assertEqual(len(CONTROL_ALLOWLIST), 0)
        for cap in CONTROL_SERVICE.capabilities():
            self.assertFalse(cap["executable"])
            self.assertIn(cap["confidence"], CONFIDENCE_LEVELS)
            self.assertIn(cap["fc"], (6, 16))

    def test_unknown_register_is_rejected(self):
        service = ControlService()
        for bad in ("184", "256_raw", "config.max_solar_power_limitt"):
            with self.assertRaises(ControlRejected):
                service.validate(bad, 1)
        self.assertEqual(CONTROL_SERVICE.capability("184"), None)

    def test_non_allowlisted_capability_is_rejected(self):
        with self.assertRaises(ControlRejected):
            CONTROL_SERVICE.validate("config.max_solar_power_limit", 100)

    def test_execute_always_rejects_and_audits(self):
        service = ControlService()
        with self.assertRaises(ControlRejected):
            service.execute("tou.soc_1", 80, initiator="test")
        entries = service.audit()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["initiator"], "test")
        self.assertEqual(entries[0]["result"], "rejected")
        self.assertIn("disabled", entries[0]["detail"])
        self.assertTrue(entries[0]["timestamp"].endswith("Z"))

    def test_soc_at_256_conflict_is_marked_critical(self):
        cap = CONTROL_SERVICE.capability("tou.power_1_or_soc_legacy")
        self.assertEqual(cap.register_address, 256)
        self.assertEqual(cap.confidence, "CONFLICT")
        self.assertEqual(cap.risk, "critical")
        soc = CONTROL_SERVICE.capability("tou.soc_1")
        self.assertEqual(soc.register_address, 268)
        self.assertNotEqual(cap.register_address, soc.register_address)

    def test_no_modbus_write_in_module_source(self):
        path = os.path.join(SERVER_DIR, "control_capability.py")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        for forbidden in ("write_register", "write_registers", "sendall", "ModbusTcpTransport",
                          "read_holding_registers"):
            self.assertNotIn(forbidden, source)


class TestControlApi(unittest.TestCase):
    def setUp(self):
        os.environ.pop("SUNLINK_API_KEY", None)
        self.client = TestClient(deye_gateway.app)

    def tearDown(self):
        self.client.close()

    def test_capabilities_endpoint_is_read_only(self):
        response = self.client.get("/api/control/capabilities")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["writes_enabled"], False)
        self.assertEqual(body["allowlist_size"], 0)
        self.assertEqual(len(body["capabilities"]), 11)
        self.assertEqual(body["confidence_counts"]["CONFIRMED_MODEL"], 0)
        self.assertNotIn("secret", str(body).lower())

    def test_audit_endpoint_is_read_only(self):
        response = self.client.get("/api/control/audit")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["writes_enabled"])

    def test_no_command_execution_endpoint(self):
        methods = {method for route in deye_gateway.app.routes
                   if getattr(route, "path", "").startswith("/api/control/")
                   for method in (getattr(route, "methods", None) or set())}
        self.assertEqual(methods, {"GET"})

        for method in ("post", "put", "patch", "delete"):
            kwargs = {} if method == "delete" else {"json": {"id": "tou.soc_1", "value": 80}}
            response = getattr(self.client, method)("/api/control/execute", **kwargs)
            self.assertEqual(response.status_code, 404)
            self.assertTrue(response.headers["content-type"].startswith("application/json"))

    def test_existing_health_and_telemetry_contracts_untouched(self):
        health = self.client.get("/api/health").json()
        self.assertFalse(health["auth_enabled"])
        self.assertEqual(self.client.get("/api/telemetry/full").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)


if __name__ == "__main__":
    unittest.main()
