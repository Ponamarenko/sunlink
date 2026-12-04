"""Stage 95: read-only AM3 diagnostic session tests."""

import os
import sys
import threading
import unittest
from dataclasses import dataclass
from pathlib import Path

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from modbus.am3_diagnostics import (  # noqa: E402
    ALLOWED_FUNCTIONS, DIAGNOSTIC_GROUPS, FC03, FC04, MAX_REGISTERS_PER_READ,
    MAX_REQUESTS_PER_SESSION, UNIT_ID_ALLOWLIST, DiagnosticRejected,
    DiagnosticSession, LcdObservation, classify_error, session_from_json,
)
from modbus.modbus_tcp_transport import (  # noqa: E402
    ModbusDisconnect, ModbusInvalidResponse, ModbusTimeout, StaleReplyError,
)
from modbus.read_only_modbus_client import ModbusReadError  # noqa: E402


@dataclass
class FakeResponse:
    registers: tuple
    transaction_id: int
    raw_request_hex: str = "AA"
    raw_response_hex: str = "BB"


class FakeClient:
    """Existing-owner stand-in: serialised, records every call."""

    def __init__(self, lock=None, fail=None):
        self.lock = lock
        self.calls = []
        self.fail = fail or {}
        self.held_during_read = []

    def read_with_details(self, address, count, unit_id):
        if self.lock is not None:
            self.held_during_read.append(self.lock.locked())
        self.calls.append((address, count, unit_id))
        error = self.fail.get(address)
        if error is not None:
            raise error
        return FakeResponse(tuple(1000 + address + i for i in range(count)), len(self.calls))


def enabled(client=None, lock=None):
    client = client or FakeClient()
    session = DiagnosticSession(client, lock)
    session.enable("local-owner: bench session")
    return session, client


class TestDiagnosticGuards(unittest.TestCase):
    def test_disabled_by_default_and_explicit_opt_in(self):
        session = DiagnosticSession(FakeClient())
        self.assertFalse(session.enabled)
        with self.assertRaises(DiagnosticRejected):
            session.read(1, ((184, 1),))
        with self.assertRaises(DiagnosticRejected):
            session.enable("")
        session.enable("local-owner: bench")
        self.assertTrue(session.enabled)
        self.assertEqual(session.owner_action, "local-owner: bench")
        session.disable()
        self.assertFalse(session.enabled)
        with self.assertRaises(DiagnosticRejected):
            session.read(1, ((184, 1),))

    def test_unit_id_allowlist_no_enumeration(self):
        session, client = enabled()
        for bad in (0, 4, 10, 247, "1"):
            with self.assertRaises(DiagnosticRejected):
                session.read(bad, ((184, 1),))
        self.assertEqual(client.calls, [])
        for good in UNIT_ID_ALLOWLIST:
            session.check_unit(good)
        self.assertEqual([c[2] for c in client.calls], [1, 2, 3])
        self.assertEqual(client.calls[0][:2], (184, 1))  # one read per unit

    def test_only_fc03_or_fc04_and_fc04_is_honestly_unsupported(self):
        self.assertEqual(ALLOWED_FUNCTIONS, (FC03, FC04))
        session, _ = enabled()
        with self.assertRaises(DiagnosticRejected):
            session.read(1, ((184, 1),), function=6)
        with self.assertRaises(DiagnosticRejected):
            session.read(1, ((184, 1),), function=16)
        with self.assertRaises(DiagnosticRejected):
            session.read(1, ((184, 1),), function=FC04)

    def test_range_and_budget_limits(self):
        session, client = enabled()
        for bad in (((-1, 1),), ((0x10000, 1),), ((184, 0),), ((184, 9),), ((184, -1),)):
            with self.assertRaises(DiagnosticRejected):
                session.read(1, bad)
        self.assertEqual(client.calls, [])
        self.assertEqual(MAX_REGISTERS_PER_READ, 8)
        self.assertLessEqual(MAX_REQUESTS_PER_SESSION, 24)

    def test_groups_are_fixed_and_bounded(self):
        self.assertEqual(set(DIAGNOSTIC_GROUPS), {
            "battery_current_limits", "legacy_config", "tou_all",
            "tou_power_256", "tou_soc_268",
        })
        for blocks in DIAGNOSTIC_GROUPS.values():
            self.assertTrue(blocks)
            for address, count in blocks:
                self.assertLessEqual(count, MAX_REGISTERS_PER_READ)
        self.assertEqual(DIAGNOSTIC_GROUPS["tou_all"], ((248, 8), (256, 8), (264, 8), (272, 8)))
        session, _ = enabled()
        with self.assertRaises(DiagnosticRejected):
            session.read_group(1, "all-registers")
        with self.assertRaises(DiagnosticRejected):
            session.read_group(4, "legacy_config")


class TestRawReads(unittest.TestCase):
    def test_raw_words_are_not_interpreted(self):
        lock = threading.Lock()
        session, client = enabled(lock=lock)
        reads = session.read_group(1, "tou_power_256")
        self.assertEqual(len(reads), 1)
        self.assertEqual(reads[0].raw_words, (1256,))
        self.assertEqual(reads[0].transaction_id, 1)
        self.assertEqual(reads[0].request_hex, "AA")
        report = session.report()
        self.assertEqual(report["confidence"], "RAW_ONLY — no register semantics confirmed")
        self.report = report
        self.assertNotIn("soc", str(report["per_address"]).lower().replace("raw words", ""))
        self.assertTrue(all(client.held_during_read))  # serialised through the same lock

    def test_error_classes_are_separate_and_never_become_values(self):
        errors = {
            210: ModbusTimeout("no response before timeout"),
            211: ModbusDisconnect("connection closed before response"),
            230: StaleReplyError("transaction id 7 != 9"),
            232: ModbusInvalidResponse("protocol id 2 != 0"),
            233: ModbusReadError("reg 233: empty response"),
        }
        session, _ = enabled()
        session._client = FakeClient(fail=errors)
        session.check_unit(1)  # 184 -> ok
        for address in (210, 211, 230, 232, 233):
            session.read(1, ((address, 1),), group="error-classification")
        counts = session.error_counts
        self.assertEqual(counts["timeout"], 1)
        self.assertEqual(counts["disconnect"], 1)
        self.assertEqual(counts["stale_reply"], 1)
        self.assertEqual(counts["protocol_error"], 2)
        self.assertEqual(counts["ok"], 1)
        for read in session.reads:
            if read.error_class:
                self.assertEqual(read.raw_words, ())

    def test_classify_error(self):
        self.assertEqual(classify_error(ModbusTimeout("timeout"))[0], "timeout")
        self.assertEqual(classify_error(ModbusDisconnect("closed"))[0], "disconnect")
        self.assertEqual(classify_error(StaleReplyError("byte count 2 != 4"))[0], "stale_reply")
        self.assertEqual(classify_error(ModbusInvalidResponse("protocol id"))[0], "protocol_error")
        self.assertEqual(classify_error(ValueError("x"))[0], "other_error")

    def test_repeatability_stability_and_unit_differences(self):
        session, _ = enabled()
        session.read(1, ((256, 1),), group="tou_power_256")
        session.read(1, ((256, 1),), group="tou_power_256")
        session.read(2, ((268, 1),), group="tou_soc_268")
        session.record_lcd(LcdObservation(
            timestamp="2026-12-04T10:00:00Z", mode="Battery first",
            lcd_label="TOU SOC 1", lcd_value="80", unit_id=1,
            raw_value=1256, address=256, conditions="LCD and read within 30 s",
        ))
        report = session.report()
        self.assertEqual(report["per_address"]["256"]["samples"], 2)
        self.assertTrue(report["per_address"]["256"]["repeatable"])
        self.assertTrue(report["per_address"]["256"]["stable"])
        self.assertEqual(report["unit_ids_checked"], [1, 2])
        self.assertEqual(len(report["lcd_observations"]), 1)
        self.assertEqual(report["error_counts"]["ok"], 3)
        exported = session.export_json()
        self.assertIn("1256", exported)
        self.assertIn('unit_id,group', session.export_csv())

    def test_session_restore_for_report_only(self):
        session, _ = enabled()
        session.check_unit(1)
        payload = __import__("json").loads(session.export_json())
        restored = session_from_json(payload, client=None)
        self.assertEqual(len(restored.reads), 1)
        self.assertEqual(restored.reads[0].raw_words, (1184,))
        self.assertEqual(restored.requests, 1)
        self.assertEqual(restored.error_counts["ok"], 1)
        self.assertEqual(restored.report()["confidence"], "RAW_ONLY — no register semantics confirmed")


class TestSingleOwnerAndNoWrites(unittest.TestCase):
    def test_diagnostic_module_creates_no_client_and_no_writes(self):
        source = Path(SERVER_DIR, "modbus", "am3_diagnostics.py").read_text(encoding="utf-8")
        for forbidden in (
            "ModbusTcpTransport(", "ReadOnlyModbusClient(", "write_register",
            "write_registers", "sendall", "socket.create_connection", "0x06", "0x10",
        ):
            self.assertNotIn(forbidden, source)

    def test_polling_service_attaches_existing_client_and_lock(self):
        from services.deye_polling_service import DeyePollingService

        client = FakeClient()
        poller = DeyePollingService.__new__(DeyePollingService)
        poller._client = client
        poller._cycle_lock = threading.Lock()
        poller._am3_diagnostics = None
        session = poller.attach_am3_diagnostics()
        self.assertIs(session._client, client)
        self.assertIs(session._lock, poller._cycle_lock)
        self.assertFalse(session.enabled)
        with self.assertRaises(RuntimeError):
            poller.attach_am3_diagnostics()

    def test_lcd_unit_allowlist(self):
        session, _ = enabled()
        with self.assertRaises(DiagnosticRejected):
            session.record_lcd(LcdObservation("t", "m", "l", "v", 4, 1, 256))


if __name__ == "__main__":
    unittest.main()
