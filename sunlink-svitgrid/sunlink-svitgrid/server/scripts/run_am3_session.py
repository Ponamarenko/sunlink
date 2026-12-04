#!/usr/bin/env python3
"""Stage 97 — one-command, read-only AM3 diagnostic session runner.

The owner runs exactly ONE command. The runner:
  * preflights root, service state, files and a session lock;
  * records the original service state;
  * stops sunlink-https.service ONLY after successful preflight;
  * runs the Stage 96 session via the EXISTING Modbus owner
    (build_production_poller -> attach_am3_diagnostics -> DiagnosticSession);
  * ALWAYS restores the service in `finally` (success, error, signal, Ctrl-C);
  * verifies the service is active again and records that separately.

No Modbus implementation is duplicated here. No FC06/FC16, no writes, no
Unit ID enumeration: only Unit ID 1, only FC03, only Stage 95 limits.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from modbus.am3_diagnostics import DiagnosticSession  # noqa: E402

SERVICE_NAME = "sunlink-https.service"
OUTPUT_DIR = SERVER_DIR / "am3-session"
SESSION_FILE = "am3-session-96.json"
LCD_TEMPLATE = "lcd-96.csv"
REPORT_FILE = "am3-report-96.json"
RAW_FILE = "am3-raw-96.csv"
RESULT_FILE = "run-result.json"
README_FILE = "README.txt"
LOCK_FILE = OUTPUT_DIR / "am3-session.lock"

LCD_HEADER = [
    "timestamp", "mode", "lcd_label", "lcd_value", "unit_id",
    "raw_value", "address", "conditions",
]
LCD_ROWS = [
    ["", "", "SOC", "", "1", "", "184", "до / після читання, режим: ____"],
    ["", "", "Напруга батареї", "", "1", "", "183", "тільки перегляд LCD"],
    ["", "", "Струм батареї", "", "1", "", "191", "тільки перегляд LCD"],
    ["", "", "Потужність батареї", "", "1", "", "190", "тільки перегляд LCD"],
    ["", "", "PV1", "", "1", "", "186", "тільки перегляд LCD"],
    ["", "", "PV2", "", "1", "", "187", "тільки перегляд LCD"],
    ["", "", "PV3", "", "1", "", "188", "тільки перегляд LCD"],
    ["", "", "Grid", "", "1", "", "169", "тільки перегляд LCD"],
    ["", "", "Load", "", "1", "", "175", "тільки перегляд LCD"],
    ["", "", "TOU (перегляд)", "", "1", "", "248-279", "не змінювати налаштування"],
]

# Stage 96 plan: Unit ID 1 only, fixed groups, FC03, stop on first error.
SESSION_STEPS: Tuple[Tuple[str, str], ...] = (
    ("unit-id-check", "check"),
    ("210-211", "battery_current_limits"),
    ("230-233", "legacy_config"),
    ("256", "tou_power_256"),
    ("268", "tou_soc_268"),
    ("248-279", "tou_all"),
)


class RunnerError(RuntimeError):
    """Preflight or restoration failure; no diagnostic was started."""


class Systemctl:
    """Thin subprocess wrapper; tests inject a fake with the same methods."""

    def __init__(self, service: str = SERVICE_NAME, runner: Callable = subprocess.run) -> None:
        self.service = service
        self._run = runner

    def _show(self, *properties: str) -> Dict[str, str]:
        result = self._run(
            ["systemctl", "show", self.service, "--no-pager", "-p", "LoadState",
             "-p", "ActiveState", "-p", "MainPID"],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode != 0:
            return {}
        return dict(
            line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
        )

    def snapshot(self) -> Dict[str, str]:
        return self._show()

    def exists(self) -> bool:
        return self.snapshot().get("LoadState") == "loaded"

    def is_active(self) -> bool:
        return self.snapshot().get("ActiveState") == "active"

    def stop(self) -> bool:
        result = self._run(
            ["systemctl", "stop", self.service], capture_output=True, text=True, timeout=30
        )
        return result.returncode == 0

    def start(self) -> bool:
        result = self._run(
            ["systemctl", "start", self.service], capture_output=True, text=True, timeout=30
        )
        return result.returncode == 0


class SessionLock:
    """Non-blocking advisory lock; prevents a second diagnostic session."""

    def __init__(self, path: Path = LOCK_FILE) -> None:
        self.path = path
        self._handle = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("a+")
        try:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._handle.close()
            self._handle = None
            raise RunnerError("another AM3 diagnostic session is already running") from exc
        self._handle.seek(0)
        self._handle.truncate()
        self._handle.write(f"{os.getpid()} {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n")
        self._handle.flush()

    def release(self) -> None:
        if self._handle is not None:
            try:
                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
            finally:
                self._handle.close()
                self._handle = None


def default_poller_factory():
    """The ONLY Modbus entry point: the existing production owner."""
    from data_source_config import DataSourceConfig
    from services.production_pipeline import build_production_poller

    return build_production_poller(DataSourceConfig.from_env())


def write_bundle(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    with (output / LCD_TEMPLATE).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(LCD_HEADER)
        writer.writerows(LCD_ROWS)
    (output / README_FILE).write_text(
        "AM3 read-only diagnostic bundle\n"
        "1) Fill lcd-96.csv from the inverter LCD BEFORE/AFTER the session "
        "(timestamp, mode, LCD label/value, Unit ID 1, conditions). Do not change settings.\n"
        "2) Send am3-session-96.json + lcd-96.csv to the developer.\n"
        "3) am3-report-96.json is built automatically from real raw reads only; "
        "if the session failed it contains the error and partial reads, never invented values.\n"
        "4) run-result.json records diagnostic and service-restoration exit codes separately.\n",
        encoding="utf-8",
    )


def run_steps(session: DiagnosticSession, interrupt: Optional[Callable[[], bool]] = None) -> Tuple[str, str]:
    """Run the fixed Stage 96 steps; stop immediately on any error."""
    for name, group in SESSION_STEPS:
        if interrupt is not None and interrupt():
            raise KeyboardInterrupt("interrupted by owner")
        if group == "check":
            reads = [session.check_unit(1)]
        else:
            reads = session.read_group(1, group)
        bad = [r for r in reads if r.error_class]
        if bad:
            classes = ",".join(sorted({r.error_class for r in bad}))
            return name, f"stopped on {classes}"
    return "", ""


def run_session(
    output: Path = OUTPUT_DIR,
    systemd: Optional[Systemctl] = None,
    poller_factory: Callable = default_poller_factory,
    lock: Optional[SessionLock] = None,
    euid_fn: Callable[[], int] = os.geteuid,
    owner_action: str = "owner: one-command AM3 read-only session, Unit ID 1",
    interrupt: Optional[Callable[[], bool]] = None,
) -> int:
    """Return 0 only if diagnostic succeeded AND the service was restored."""
    systemd = systemd or Systemctl()
    lock = lock or SessionLock(output / "am3-session.lock")
    output = Path(output)
    write_bundle(output)

    # -- preflight (before any service change) -----------------------------
    if euid_fn() != 0:
        raise RunnerError("run as root (use sudo)")
    if not systemd.exists():
        raise RunnerError(f"{SERVICE_NAME} does not exist")
    initial = systemd.snapshot()
    if not systemd.is_active():
        raise RunnerError(f"{SERVICE_NAME} is not active before the session")
    for required in ("data_source_config.py", "services/production_pipeline.py",
                     "modbus/am3_diagnostics.py"):
        if not (SERVER_DIR / required).is_file():
            raise RunnerError(f"missing required file: {required}")
    if not os.access(output, os.W_OK):
        raise RunnerError(f"output directory is not writable: {output}")
    lock.acquire()

    result: Dict[str, object] = {
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "service_before": initial,
        "service_stopped": False,
        "service_restored": False,
        "service_restore_active": False,
        "diagnostic_exit_code": 1,
        "diagnostic_error": "",
        "stop_step": "",
        "unit_ids_used": [1],
        "functions_used": [3],
        "owner_action": owner_action,
    }
    session: Optional[DiagnosticSession] = None
    diagnostic_error = ""
    diag_exit = 1
    stop_step = ""

    try:
        # Mark the intent BEFORE calling stop: if systemctl times out or
        # raises, the service may already be down. `finally` must still try
        # to restore it.
        result["service_stopped"] = True
        if not systemd.stop():
            raise RunnerError("systemctl stop failed; diagnostic was not started")

        poller, client, transport = poller_factory()
        session = poller.attach_am3_diagnostics()
        if session.enabled:
            raise RunnerError("diagnostic session was not disabled by default")
        session.enable(owner_action)
        stop_step, detail = run_steps(session, interrupt=interrupt)
        result["stop_step"] = stop_step
        if stop_step:
            result["diagnostic_error"] = detail
        else:
            diag_exit = 0
        session.disable()
        poller.close()
    except Exception as exc:  # real error, never masked by invented data
        diagnostic_error = f"{type(exc).__name__}: {exc}"
        result["diagnostic_error"] = diagnostic_error
        try:
            if session is not None:
                session.disable()
        except Exception:
            pass
    finally:
        # ALWAYS restore, including on signal / KeyboardInterrupt / any error.
        try:
            if result["service_stopped"]:
                result["service_restored"] = bool(systemd.start())
                result["service_restore_active"] = bool(systemd.is_active())
            else:
                result["service_restored"] = True
                result["service_restore_active"] = bool(systemd.is_active())
        except Exception as exc:
            result["service_restore_error"] = f"{type(exc).__name__}: {exc}"
        result["diagnostic_exit_code"] = diag_exit if not diagnostic_error else 1
        result["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        # Persist REAL partial results; no synthetic readings on any path.
        if session is not None:
            (output / SESSION_FILE).write_text(session.export_json(), encoding="utf-8")
            report = session.report()
            report["run_error"] = result["diagnostic_error"]
            (output / REPORT_FILE).write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (output / RAW_FILE).write_text(session.export_csv(), encoding="utf-8")
        else:
            for name in (SESSION_FILE, REPORT_FILE, RAW_FILE):
                (output / name).write_text(
                    json.dumps({
                        "run_error": result["diagnostic_error"] or "diagnostic did not start",
                        "raw_reads": [], "confidence": "NO DATA — session did not start",
                    }, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
        (output / RESULT_FILE).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        lock.release()

    if diagnostic_error and "systemctl stop" in diagnostic_error:
        raise RunnerError(diagnostic_error)
    if not result["service_restored"] or not result["service_restore_active"]:
        result["restore_failed"] = True
        (output / RESULT_FILE).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return 2
    return int(result["diagnostic_exit_code"])


def _signal_handler(signum, frame):
    raise KeyboardInterrupt(f"interrupted by signal {signum}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--owner-action", default="owner: one-command AM3 read-only session, Unit ID 1")
    args = parser.parse_args(argv)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, _signal_handler)
    try:
        return run_session(output=args.output_dir, owner_action=args.owner_action)
    except RunnerError as exc:
        print(f"AM3 runner preflight error: {exc}", file=sys.stderr)
        return 3
    except KeyboardInterrupt as exc:
        print(f"AM3 runner interrupted: {exc}", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
