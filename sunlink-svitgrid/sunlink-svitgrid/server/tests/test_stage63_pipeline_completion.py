"""Stage 63 — устранение потерь телеметрии и ложной свежести.

Только mock/fixtures и локальные JSON. Никаких физических Modbus-запросов,
записей, второго poller или изменения production.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from domain.models import DataSource  # noqa: E402
from domain.telemetry import TelemetrySnapshot, TelemetryValue, utc_now_iso  # noqa: E402
from modbus.mock_fc03_transport import MockFc03Transport  # noqa: E402
from modbus.read_only_modbus_client import ReadOnlyModbusClient  # noqa: E402
from services.deye_polling_service import (  # noqa: E402
    DeyePollingService, PollerAlreadyRunning,
)
from services.telemetry_hub import TelemetryHub, hub  # noqa: E402
from storage.sqlite_repository import SQLiteMeasurementRepository  # noqa: E402

import deye_gateway  # noqa: E402


INVERTER = "deye_sg02lp1_am3"


def value(name, number, ts, *, origin=None, carried=False, quality="valid",
          confidence="corroborated", unit="W", address=None):
    return TelemetryValue(
        parameter_name=name, normalized_value=number, unit=unit, timestamp=ts,
        confidence=confidence, quality=quality, raw_value=None,
        register_address=address, last_updated=ts, origin=origin,
        carried_over=carried,
    )


def make_poller(transport=None, repo=None, publisher=None):
    transport = transport or MockFc03Transport({184: 94})
    transport.connected = True
    poller = DeyePollingService(
        ReadOnlyModbusClient(transport), repository=repo, publisher=publisher,
        poll_interval=0.05, reconnect_backoff=0.05, max_backoff=0.1,
    )
    return poller, transport


class _Fixture:
    def __init__(self, transport=None):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.db_path = tmp.name
        self.repo = SQLiteMeasurementRepository(self.db_path)
        self.poller, self.transport = make_poller(transport, self.repo)
        self.gateway = deye_gateway.DeyeGateway(deye_gateway.CONFIG, self.repo, self.poller)
        self.poller.set_publisher(self.gateway.publish_snapshot)
        self.old = (deye_gateway.gateway, deye_gateway._repository)
        deye_gateway.gateway, deye_gateway._repository = self.gateway, self.repo

    def close(self):
        deye_gateway.gateway, deye_gateway._repository = self.old
        self.repo.close()
        os.unlink(self.db_path)


class TestFieldProvenance(unittest.TestCase):
    def test_new_metadata_is_backward_compatible(self):
        ts = utc_now_iso()
        item = value("battery_soc", 94.0, ts, origin="active_poll")
        data = item.to_dict()
        for key in ("raw_value", "normalized_value", "unit", "confidence",
                    "quality", "address", "timestamp", "verification"):
            self.assertIn(key, data)
        self.assertEqual(data["last_updated"], ts)
        self.assertEqual(data["origin"], "active_poll")
        self.assertFalse(data["carried_over"])

    def test_carried_extended_values_are_not_relabeled_as_fresh(self):
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        poller, _ = make_poller()
        poller._extended_values["battery_voltage"] = value(
            "battery_voltage", 53.0, old_ts, origin="extended_poll"
        )
        snap = poller.read()
        carried = snap.values["battery_voltage"]
        self.assertTrue(carried.carried_over)
        self.assertEqual(carried.last_updated, old_ts)
        self.assertEqual(carried.timestamp, old_ts)

        active = snap.values["battery_soc"]
        self.assertFalse(active.carried_over)
        self.assertEqual(active.origin, "active_poll")
        self.assertEqual(active.last_updated, snap.timestamp)

    def test_failed_cycle_does_not_make_old_values_fresh(self):
        transport = MockFc03Transport({184: 94})
        transport.connected = True
        original = transport.read_holding_registers
        transport.read_holding_registers = lambda *a, **k: (_ for _ in ()).throw(
            TimeoutError("offline")
        )
        poller, _ = make_poller(transport)
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        poller._extended_values["battery_voltage"] = value(
            "battery_voltage", 53.0, old_ts, origin="extended_poll"
        )
        before = poller.get_status()["last_success"]
        snap = poller.read()
        self.assertFalse(snap.connection_ok)
        self.assertTrue(snap.stale)
        self.assertEqual(poller.get_status()["last_success"], before)
        self.assertTrue(snap.values["battery_voltage"].carried_over)
        transport.read_holding_registers = original

    def test_hub_reports_updated_and_stale_fields(self):
        local = TelemetryHub(stale_after_seconds=90)
        now = utc_now_iso()
        old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        snap = TelemetrySnapshot(
            INVERTER, DataSource.DEYE_MODBUS, now, True,
            {
                "battery_soc": value("battery_soc", 94.0, now, origin="active_poll"),
                "battery_voltage": value("battery_voltage", 53.0, old, carried=True),
            },
        )
        publish = local.publish(snap, {"last_success": now})
        self.assertEqual(publish.updated_fields, ("battery_soc",))
        self.assertEqual(publish.stale_fields, ("battery_voltage",))
        self.assertIn("updated_fields", publish.ws_status())
        self.assertIn("stale_fields", publish.ws_status())

        later = local.publish(snap, {"last_success": now})
        self.assertEqual(later.updated_fields, publish.updated_fields)
        self.assertEqual(later.stale_fields, publish.stale_fields)
        self.assertGreater(later.sequence, publish.sequence)
        self.assertEqual(
            later.snapshot.values["battery_voltage"].last_updated, old
        )

    def test_zero_null_and_missing_are_distinct(self):
        ts = utc_now_iso()
        snap = TelemetrySnapshot(
            INVERTER, DataSource.DEYE_MODBUS, ts, True,
            {
                "grid_power": value("grid_power", 0.0, ts, origin="active_poll"),
                "battery_power": TelemetryValue(
                    "battery_power", None, "W", ts, "provisional", "unavailable"
                ),
            },
        )
        data = snap.to_read_all_dict()
        self.assertEqual(data["grid_power"]["normalized_value"], 0.0)
        self.assertIsNone(data["battery_power"]["normalized_value"])
        self.assertNotIn("load_power", data)
        self.assertFalse(data["grid_power"]["carried_over"])


class TestTransportSerialization(unittest.TestCase):
    def test_pv_total_power_is_emitted_in_flat_and_ws_shape(self):
        ts = utc_now_iso()
        values = {
            name: value(name, number, ts, origin="active_poll", unit="W", address=addr)
            for name, number, addr in (
                ("pv1_power", 100.0, 186), ("pv2_power", 200.0, 187),
                ("pv3_power", 300.0, 188),
            )
        }
        complete = TelemetrySnapshot(INVERTER, DataSource.DEYE_MODBUS, ts, True, values)
        flat = complete.to_read_all_dict()
        self.assertEqual(flat["pv_total_power"]["normalized_value"], 600.0)
        self.assertEqual(flat["pv_total_power"]["confidence"], "calculated")
        self.assertEqual(flat["pv_total_power"]["origin"], "calculated")

        partial = TelemetrySnapshot(
            INVERTER, DataSource.DEYE_MODBUS, ts, True,
            {k: values[k] for k in ("pv1_power", "pv2_power")},
        )
        self.assertEqual(
            partial.to_read_all_dict()["pv_total_power"]["normalized_value"], 300.0
        )
        empty = TelemetrySnapshot(INVERTER, DataSource.DEYE_MODBUS, ts, True, {})
        self.assertNotIn("pv_total_power", empty.to_read_all_dict())

    def test_rest_flat_aliases_use_real_grid_and_load_power(self):
        flat = deye_gateway._flat_live(
            {
                "grid_power": {"normalized_value": -250.0},
                "load_power": {"normalized_value": 850.0},
            },
            {"connection_status": True},
        )
        self.assertEqual(flat["p_grid"], -250.0)
        self.assertEqual(flat["p_load"], 850.0)
        empty = deye_gateway._flat_live({}, {"connection_status": False})
        self.assertIsNone(empty["p_grid"])
        self.assertIsNone(empty["p_load"])
        self.assertIsNone(empty["p_sun"])

    def test_rest_and_ws_semantic_parity(self):
        from fastapi.testclient import TestClient

        fixture = _Fixture()
        try:
            with TestClient(deye_gateway.app) as client:
                raw = client.get("/api/live/raw").json()
                full = client.get("/api/telemetry/full").json()
                with client.websocket_connect("/ws") as ws:
                    frame = ws.receive_json()
            self.assertEqual(raw["batt_soc"], full["categories"]["battery"]["soc"]["normalized_value"])
            self.assertEqual(frame["data"]["battery_soc"]["normalized_value"], raw["batt_soc"])
            self.assertEqual(frame["status"]["stale"], full["stale"])
            self.assertEqual(frame["sequence"], full["sequence"])
        finally:
            fixture.close()

    def test_no_extra_modbus_calls_from_rest_or_ws(self):
        from fastapi.testclient import TestClient

        fixture = _Fixture()
        try:
            before = fixture.transport.request_count
            with patch.object(
                fixture.gateway, "read_all_registers",
                side_effect=AssertionError("transport consumers must not read"),
            ):
                with TestClient(deye_gateway.app) as client:
                    for _ in range(3):
                        client.get("/api/live/raw")
                        client.get("/api/telemetry/full")
                    with client.websocket_connect("/ws") as ws:
                        ws.receive_json()
            self.assertEqual(fixture.transport.request_count, before)
        finally:
            fixture.close()

    def test_legacy_api_keys_are_preserved(self):
        from fastapi.testclient import TestClient

        fixture = _Fixture()
        try:
            with TestClient(deye_gateway.app) as client:
                raw = client.get("/api/live/raw").json()
                full = client.get("/api/telemetry/full").json()
                status = client.get("/status").json()
            for key in ("p_sun", "p_load", "p_batt", "p_grid", "batt_soc", "source", "timestamp"):
                self.assertIn(key, raw)
            self.assertIn("categories", full)
            self.assertIn("stale", full)
            for key in ("connection_status", "last_update", "source"):
                self.assertIn(key, status)
        finally:
            fixture.close()


class TestStage62ContractUnchanged(unittest.TestCase):
    def test_catalog_confidence_counts_are_unchanged(self):
        path = os.path.normpath(os.path.join(
            SERVER_DIR, "..", "..", "docs", "stages", "stage62-parameter-catalog.json"
        ))
        with open(path, encoding="utf-8") as handle:
            catalog = json.load(handle)
        counts = {}
        for item in catalog["parameters"]:
            counts[item["confidence"]] = counts.get(item["confidence"], 0) + 1
        self.assertEqual(counts["CONFIRMED_MODEL"], 5)
        self.assertEqual(counts["CONFLICT"], 18)
        self.assertEqual(len(catalog["parameters"]), 111)

    def test_only_one_poller_owner(self):
        poller, _ = make_poller()
        poller.start()
        poller.start()
        self.assertTrue(poller.is_running())
        other, _ = make_poller()
        with self.assertRaises(PollerAlreadyRunning):
            other.start()
        other.stop()
        poller.stop()


if __name__ == "__main__":
    unittest.main()
