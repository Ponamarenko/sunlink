"""Stage 97: one-command runner tests on fake systemd and fake Modbus."""

import json
import os
import sys
import tempfile
import threading
import unittest
from dataclasses import dataclass
from pathlib import Path

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(SERVER_DIR, "scripts")
for path in (SERVER_DIR, SCRIPTS_DIR):
    if path not in sys.path:
        sys.path.insert(0, path)

from modbus.am3_diagnostics import (  # noqa: E402
    DiagnosticRejected, DiagnosticSession, LcdObservation,
)
from modbus.modbus_tcp_transport import ModbusTimeout  # noqa: E402
from run_am3_session import (  # noqa: E402
    LCD_TEMPLATE, RAW_FILE, README_FILE, REPORT_FILE, RESULT_FILE,
    SESSION_FILE, SESSION_STEPS, RunnerError, Systemctl, run_session, write_bundle,
)


@dataclass
class FakeResult:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


class FakeSystemctl:
    def __init__(self, active=True, loaded=True, fail_start=False, fail_stop=False):
        self.loaded = loaded
        self.active = active
        self.fail_start = fail_start
        self.fail_stop = fail_stop
        self.calls = []

    def snapshot(self):
        return {
            "LoadState": "loaded" if self.loaded else "not-found",
            "ActiveState": "active" if self.active else "inactive",
            "MainPID": "1234",
        }

    def exists(self):
        return self.loaded

    def is_active(self):
        return self.active

    def stop(self):
        self.calls.append("stop")
        if self.fail_stop:
            return False
        self.active = False
        return True

    def start(self):
        self.calls.append("start")
        if self.fail_start:
            return False
        self.active = True
        return True


@dataclass
class FakeResponse:
    registers: tuple
    transaction_id: int
    raw_request_hex: str = "AA"
    raw_response_hex: str = "BB"


class FakeClient:
    def __init__(self, fail=None):
        self.fail = fail or {}
        self.calls = []

    def read_with_details(self, address, count, unit_id):
        self.calls.append((address, count, unit_id))
        if address in self.fail:
            raise self.fail[address]
        return FakeResponse(tuple(1000 + address + i for i in range(count)), len(self.calls))


class FakePoller:
    def __init__(self, client):
        self.client = client
        self.lock = threading.Lock()
        self.session = None
        self.closed = False

    def attach_am3_diagnostics(self):
        self.session = DiagnosticSession(self.client, self.lock)
        return self.session

    def close(self):
        self.closed = True


class FakeLock:
    def __init__(self, busy=False):
        self.busy = busy
        self.released = False

    def acquire(self):
        if self.busy:
            raise RunnerError("another AM3 diagnostic session is already running")

    def release(self):
        self.released = True


def factory(fail=None):
    client = FakeClient(fail=fail)
    poller = FakePoller(client)
    return poller, client, lambda: (poller, client, object())


class TestRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, systemd=None, fail=None, poller_factory=None, lock=None,
             euid=None, interrupt=None):
        poller, client, default_factory = factory(fail)
        return run_session(
            output=self.out,
            systemd=systemd or FakeSystemctl(),
            poller_factory=poller_factory or default_factory,
            lock=lock or FakeLock(),
            euid_fn=euid or (lambda: 0),
            owner_action="owner: fake session",
            interrupt=interrupt,
        ), poller, client

    def test_success_restores_service_and_writes_full_bundle(self):
        systemd = FakeSystemctl()
        code, poller, client = self._run(systemd=systemd)
        self.assertEqual(code, 0)
        self.assertEqual(systemd.calls, ["stop", "start"])
        self.assertTrue(systemd.is_active())
        result = json.loads((self.out / RESULT_FILE).read_text())
        self.assertEqual(result["diagnostic_exit_code"], 0)
        self.assertTrue(result["service_stopped"])
        self.assertTrue(result["service_restored"])
        self.assertTrue(result["service_restore_active"])
        self.assertEqual(result["unit_ids_used"], [1])
        self.assertEqual(result["functions_used"], [3])
        session = json.loads((self.out / SESSION_FILE).read_text())
        self.assertEqual(len(session["raw_reads"]), 9)  # 1+1+1+1+1+4
        self.assertEqual({r["unit_id"] for r in session["raw_reads"]}, {1})
        self.assertTrue(all(0 <= w <= 0xFFFF for r in session["raw_reads"] for w in r["raw_words"]))
        report = json.loads((self.out / REPORT_FILE).read_text())
        self.assertEqual(report["confidence"], "RAW_ONLY — no register semantics confirmed")
        self.assertTrue((self.out / LCD_TEMPLATE).is_file())
        self.assertTrue((self.out / RAW_FILE).is_file())
        self.assertTrue((self.out / README_FILE).is_file())
        self.assertTrue(poller.closed)

    def test_first_request_error_stops_and_saves_real_partial_data(self):
        code, _, _ = self._run(fail={184: ModbusTimeout("no response before timeout")})
        self.assertEqual(code, 1)
        result = json.loads((self.out / RESULT_FILE).read_text())
        self.assertEqual(result["stop_step"], "unit-id-check")
        self.assertIn("stopped on timeout", result["diagnostic_error"])
        session = json.loads((self.out / SESSION_FILE).read_text())
        self.assertEqual(len(session["raw_reads"]), 1)
        self.assertEqual(session["raw_reads"][0]["error_class"], "timeout")
        self.assertEqual(session["raw_reads"][0]["raw_words"], [])
        report = json.loads((self.out / REPORT_FILE).read_text())
        self.assertIn("timeout", report["error_counts"])
        self.assertEqual(report["error_counts"]["timeout"], 1)

    def test_timeout_in_a_later_group_stops_immediately(self):
        code, _, client = self._run(fail={210: ModbusTimeout("timeout")})
        self.assertEqual(code, 1)
        result = json.loads((self.out / RESULT_FILE).read_text())
        self.assertEqual(result["stop_step"], "210-211")
        self.assertEqual(len(client.calls), 2)  # 184 then 210 only
        session = json.loads((self.out / SESSION_FILE).read_text())
        self.assertEqual(len(session["raw_reads"]), 2)
        self.assertEqual(session["raw_reads"][1]["error_class"], "timeout")

    def test_restoration_failure_is_recorded_separately(self):
        systemd = FakeSystemctl(fail_start=True)
        code, _, _ = self._run(systemd=systemd)
        self.assertEqual(code, 2)
        result = json.loads((self.out / RESULT_FILE).read_text())
        self.assertTrue(result["service_restored"] is False)
        self.assertTrue(result["service_restore_active"] is False)
        self.assertEqual(result["diagnostic_exit_code"], 0)  # diagnostic itself succeeded
        self.assertTrue(result.get("restore_failed"))

    def test_stop_failure_still_attempts_restore(self):
        systemd = FakeSystemctl(fail_stop=True)
        with self.assertRaises(RunnerError):
            self._run(systemd=systemd)
        self.assertEqual(systemd.calls, ["stop", "start"])
        result = json.loads((self.out / RESULT_FILE).read_text())
        self.assertTrue(result["service_stopped"])
        self.assertTrue(result["service_restored"])
        self.assertIn("systemctl stop", result["diagnostic_error"])

    def test_interruption_restores_service_and_writes_partial_results(self):
        systemd = FakeSystemctl()
        calls = {"n": 0}

        def interrupt():
            calls["n"] += 1
            return calls["n"] == 3  # interrupt before the third step

        with self.assertRaises(KeyboardInterrupt):
            self._run(systemd=systemd, interrupt=interrupt)
        self.assertEqual(systemd.calls, ["stop", "start"])
        self.assertTrue(systemd.is_active())
        self.assertTrue((self.out / SESSION_FILE).is_file())
        result = json.loads((self.out / RESULT_FILE).read_text())
        self.assertTrue(result["service_restored"])

    def test_preflight_guards(self):
        for kwargs in (
            {"euid": lambda: 1000},
            {"systemd": FakeSystemctl(loaded=False)},
            {"systemd": FakeSystemctl(active=False)},
            {"lock": FakeLock(busy=True)},
        ):
            systemd = kwargs.get("systemd", FakeSystemctl())
            with self.assertRaises(RunnerError):
                self._run(systemd=systemd, **{k: v for k, v in kwargs.items() if k != "systemd"})
            self.assertEqual(systemd.calls, [], kwargs)

    def test_no_unit_2_or_3_and_no_fc04_or_writes(self):
        _, _, client = self._run()
        self.assertEqual({unit for _, _, unit in client.calls}, {1})
        self.assertEqual(len(SESSION_STEPS), 6)
        source = Path(SCRIPTS_DIR, "run_am3_session.py").read_text(encoding="utf-8")
        for forbidden in ("check_unit(2)", "check_unit(3)", "function=4", "0x06",
                          "write_register", "sendall", "ModbusTcpTransport("):
            self.assertNotIn(forbidden, source)
        session, _ = factory()[1], None
        s = DiagnosticSession(FakeClient())
        with self.assertRaises(DiagnosticRejected):
            s.read(1, ((184, 1),), function=4)

    def test_write_bundle_template_has_lcd_columns(self):
        write_bundle(self.out)
        with (self.out / LCD_TEMPLATE).open(encoding="utf-8", newline="") as handle:
            header = next(__import__("csv").reader(handle))
        self.assertIn("timestamp", header)
        self.assertIn("lcd_value", header)
        self.assertIn("raw_value", header)
        self.assertIn("conditions", header)


if __name__ == "__main__":
    unittest.main()
