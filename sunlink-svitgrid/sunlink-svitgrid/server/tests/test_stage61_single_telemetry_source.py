"""Stage 61 — единый Telemetry Snapshot, один poller, WebSocket broadcast.

Только mock/offline-транспорт и изолированные SQLite-файлы. Ни одного
физического Modbus-запроса, записи в инвертор или изменения production.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from domain.models import DataSource, MeasurementQuality  # noqa: E402
from domain.telemetry import (  # noqa: E402
    TelemetrySnapshot,
    TelemetryValue,
    utc_now_iso,
)
from modbus.mock_fc03_transport import MockFc03Transport  # noqa: E402
from modbus.read_only_modbus_client import ReadOnlyModbusClient  # noqa: E402
from services.deye_polling_service import (  # noqa: E402
    DeyePollingService,
    PollerAlreadyRunning,
)
from services.telemetry_hub import TelemetryHub, hub  # noqa: E402
from storage.sqlite_repository import SQLiteMeasurementRepository  # noqa: E402

import deye_gateway  # noqa: E402


INVERTER = "deye_sg02lp1_am3"


def make_transport(value: int = 94) -> MockFc03Transport:
    transport = MockFc03Transport({184: value})
    transport.connected = True
    return transport


def make_poller(repo=None, transport=None, publisher=None, interval=0.05):
    transport = transport or make_transport()
    poller = DeyePollingService(
        ReadOnlyModbusClient(transport),
        repository=repo,
        poll_interval=interval,
        reconnect_backoff=0.05,
        max_backoff=0.1,
        publisher=publisher,
    )
    return poller, transport


def make_snapshot(value: float = 94.0, timestamp=None) -> TelemetrySnapshot:
    ts = timestamp or utc_now_iso()
    return TelemetrySnapshot(
        inverter_id=INVERTER,
        source=DataSource.DEYE_MODBUS,
        timestamp=ts,
        connection_ok=True,
        values={
            "battery_soc": TelemetryValue(
                parameter_name="battery_soc",
                normalized_value=value,
                unit="%",
                timestamp=ts,
                confidence="corroborated",
                quality="valid",
                raw_value=int(value),
                register_address=184,
            )
        },
    )


class _GatewayFixture:
    """Изолированный gateway + poller; восстанавливает глобалы в tearDown."""

    def __init__(self, transport=None):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        self.db_path = tmp.name
        self.repo = SQLiteMeasurementRepository(self.db_path)
        self.transport = transport or make_transport()
        self.poller, self.transport = make_poller(self.repo, self.transport)
        self.gateway = deye_gateway.DeyeGateway(
            deye_gateway.CONFIG, self.repo, self.poller
        )
        self.poller.set_publisher(self.gateway.publish_snapshot)
        self.old = (deye_gateway.gateway, deye_gateway._repository)
        deye_gateway.gateway = self.gateway
        deye_gateway._repository = self.repo

    def close(self):
        deye_gateway.gateway, deye_gateway._repository = self.old
        self.repo.close()
        os.unlink(self.db_path)


class TestSingleModbusOwner(unittest.TestCase):
    def test_only_one_poller_per_inverter_and_no_second_client(self):
        fixture = _GatewayFixture()
        try:
            fixture.poller.start()
            fixture.poller.start()  # повторный вызов — no-op
            self.assertTrue(fixture.poller.is_running())
            other, other_transport = make_poller()
            with self.assertRaises(PollerAlreadyRunning):
                other.start()
            other.stop()
            self.assertGreater(fixture.transport.request_count, 0)
        finally:
            fixture.poller.stop()
            fixture.close()

    def test_rest_clients_do_not_trigger_modbus_reads(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            before = fixture.transport.request_count
            with patch.object(
                fixture.gateway, "read_all_registers",
                side_effect=AssertionError("REST must not read registers"),
            ):
                with TestClient(deye_gateway.app) as client:
                    for _ in range(3):
                        self.assertEqual(client.get("/api/live/raw").status_code, 200)
                        self.assertEqual(client.get("/api/telemetry/full").status_code, 200)
                        self.assertEqual(client.get("/api/telemetry/quality").status_code, 200)
                        self.assertEqual(client.get("/status").status_code, 200)
            self.assertEqual(fixture.transport.request_count, before)
        finally:
            fixture.close()

    def test_all_endpoints_keep_legacy_keys(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            with TestClient(deye_gateway.app) as client:
                raw = client.get("/api/live/raw").json()
                full = client.get("/api/telemetry/full").json()
                status = client.get("/status").json()
                quality = client.get("/api/telemetry/quality").json()
            for key in ("p_sun", "p_load", "p_grid", "batt_soc", "source", "timestamp"):
                self.assertIn(key, raw)
            self.assertEqual(raw["batt_soc"], 94.0)
            self.assertIn("categories", full)
            self.assertIn("stale", full)
            for key in ("connection_status", "last_update", "available_registers", "source"):
                self.assertIn(key, status)
            for key in ("known_parameters", "available_parameters", "categories"):
                self.assertIn(key, quality)
            self.assertIn("sequence", full)
        finally:
            fixture.close()

    def test_no_write_endpoint_or_handler_call(self):
        paths = [r.path for r in deye_gateway.app.routes if hasattr(r, "path")]
        for forbidden in ("/write", "/set-register", "/control", "/emergency-stop"):
            self.assertNotIn(forbidden, paths)
        source = open(os.path.join(SERVER_DIR, "deye_gateway.py"), encoding="utf-8").read()
        self.assertNotIn("await gateway.read_all_registers()", source)
        self.assertNotIn("FC06", source)
        self.assertNotIn("FC16", source)


class TestBroadcastAndSubscriptions(unittest.TestCase):
    def test_two_websocket_clients_share_one_snapshot_without_modbus_reads(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            before = fixture.transport.request_count
            with patch.object(
                fixture.gateway, "read_all_registers",
                side_effect=AssertionError("WS must not read registers"),
            ):
                with TestClient(deye_gateway.app) as client:
                    with client.websocket_connect("/ws") as ws1:
                        with client.websocket_connect("/ws") as ws2:
                            first1 = ws1.receive_json()
                            first2 = ws2.receive_json()
                            self.assertEqual(first1["type"], "live_data")
                            self.assertEqual(first1["sequence"], first2["sequence"])
                            self.assertEqual(first1["data"], first2["data"])
                            self.assertEqual(hub.subscriber_count(), 2)

                            fixture.gateway.publish_snapshot(make_snapshot(96.0))
                            second1 = ws1.receive_json()
                            second2 = ws2.receive_json()
                            self.assertEqual(second1["sequence"], second2["sequence"])
                            self.assertEqual(second1["sequence"], first1["sequence"] + 1)
                            self.assertEqual(
                                second1["data"]["battery_soc"]["normalized_value"], 96.0
                            )
                            self.assertEqual(second1["status"]["stale"], False)
            self.assertEqual(fixture.transport.request_count, before)
            self.assertEqual(hub.subscriber_count(), 0)
        finally:
            fixture.close()

    def test_disconnect_and_shutdown_leave_no_tasks_or_subscribers(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            with TestClient(deye_gateway.app) as client:
                self.assertTrue(hub.is_broadcasting())
                with client.websocket_connect("/ws") as ws:
                    self.assertIsNotNone(ws.receive_json())
                    self.assertEqual(hub.subscriber_count(), 1)
                self.assertEqual(hub.subscriber_count(), 0)
            self.assertFalse(hub.is_broadcasting())
            self.assertIsNone(fixture.gateway._offline_task)
        finally:
            fixture.close()

    def test_subscriber_limit_rejects_extra_clients(self):
        limited = TelemetryHub(max_subscribers=1)
        first = limited.subscribe()
        second = limited.subscribe()
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        limited.unsubscribe(first[0])
        self.assertEqual(limited.subscriber_count(), 0)


class TestSnapshotReliability(unittest.TestCase):
    def test_publication_is_atomic(self):
        local_hub = TelemetryHub(stale_after_seconds=5)

        def publish(missing: bool) -> None:
            values = {} if missing else {
                name: TelemetryValue(name, 1.0, "W", utc_now_iso(), "corroborated", "valid")
                for name in ("pv1_power", "battery_soc")
            }
            local_hub.publish(
                TelemetrySnapshot(INVERTER, DataSource.DEYE_MODBUS, utc_now_iso(), True, values)
            )

        threads = [
            threading.Thread(target=publish, args=(i % 2 == 0,))
            for i in range(60)
        ]
        for thread in threads:
            thread.start()
        for _ in range(400):
            published = local_hub.current()
            self.assertIsNotNone(published)
            keys = set(published.snapshot.values)
            self.assertTrue(keys == set() or keys == {"pv1_power", "battery_soc"})
        for thread in threads:
            thread.join()
        self.assertEqual(local_hub.current().sequence, 60)

    def test_stale_uses_last_success_and_never_recycles_old_timestamps(self):
        local_hub = TelemetryHub(stale_after_seconds=0.05)
        now = datetime.now(timezone.utc)
        fresh = make_snapshot(timestamp=now.isoformat())
        published = local_hub.publish(
            fresh, {"last_success": now.isoformat(), "state": "online"}
        )
        self.assertFalse(published.stale)

        old = now - timedelta(seconds=5)
        stale_snapshot = make_snapshot(timestamp=old.isoformat())
        published = local_hub.publish(
            stale_snapshot, {"last_success": old.isoformat(), "state": "offline"}
        )
        self.assertTrue(published.stale)
        self.assertEqual(published.snapshot.timestamp, old.isoformat())
        self.assertNotEqual(published.snapshot.timestamp, fresh.timestamp)

        time.sleep(0.1)
        recovered = local_hub.publish(
            make_snapshot(timestamp=utc_now_iso()),
            {"last_success": utc_now_iso(), "state": "online"},
        )
        self.assertFalse(recovered.stale)

    def test_cycle_error_is_published_as_stale_then_recovers_without_fake_history(self):
        transport = make_transport()
        original = transport.read_holding_registers
        state = {"n": 0}

        def flaky(address, count=1, device_id=1):
            state["n"] += 1
            if state["n"] <= 1:
                raise TimeoutError("mock timeout")
            return original(address, count, device_id)

        transport.read_holding_registers = flaky
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        repo = SQLiteMeasurementRepository(tmp.name)
        published_snapshots = []
        local_hub = TelemetryHub(stale_after_seconds=5)
        poller, _ = make_poller(
            repo, transport,
            lambda snapshot, status: published_snapshots.append(
                local_hub.publish(snapshot, status)
            ),
        )
        try:
            failed = poller.read()
            self.assertFalse(failed.connection_ok)
            self.assertIsNotNone(failed.error)
            self.assertTrue(published_snapshots[-1].stale)
            self.assertEqual(
                len(repo.get_all_latest(INVERTER)), 0, "failed cycle must not be persisted"
            )

            recovered = poller.read()
            self.assertTrue(recovered.connection_ok)
            self.assertEqual(recovered.value_of("battery_soc"), 94.0)
            self.assertFalse(published_snapshots[-1].stale)

            rows = repo.get_all_latest(INVERTER)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].parameter_name, "battery_soc")
            self.assertEqual(rows[0].quality, MeasurementQuality.VALID)
            measurement_time = rows[0].timestamp
            expected = datetime.fromisoformat(
                recovered.values["battery_soc"].timestamp
            )
            self.assertEqual(measurement_time, expected)
        finally:
            repo.close()
            os.unlink(tmp.name)

    def test_quality_uses_published_poller_status(self):
        from fastapi.testclient import TestClient

        fixture = _GatewayFixture()
        try:
            status = fixture.poller.get_status()
            fixture.gateway.publish_snapshot(make_snapshot(), status)
            with TestClient(deye_gateway.app) as client:
                quality = client.get("/api/telemetry/quality").json()
            self.assertEqual(quality["active_registers"], [184])
            self.assertEqual(quality["polling_state"], status["state"])
            self.assertIn("sequence", quality)
        finally:
            fixture.close()


if __name__ == "__main__":
    unittest.main()
