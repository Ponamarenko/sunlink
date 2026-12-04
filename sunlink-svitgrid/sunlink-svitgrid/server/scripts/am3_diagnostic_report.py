#!/usr/bin/env python3
"""Stage 95 — offline export/report tool for AM3 diagnostic sessions.

Does NOT touch Modbus, does NOT connect anywhere. Input is a JSON session
exported from the existing DeyePollingService owner via its attached
DiagnosticSession; optional LCD CSV adds manual observations.

Usage:
  python3 scripts/am3_diagnostic_report.py SESSION.json --lcd LCD.csv \
      --out-json REPORT.json --out-csv RAW.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from modbus.am3_diagnostics import LcdObservation, session_from_json  # noqa: E402


def load_lcd(path: Path):
    observations = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            observations.append(LcdObservation(
                timestamp=row.get("timestamp", ""),
                mode=row.get("mode", ""),
                lcd_label=row.get("lcd_label", ""),
                lcd_value=row.get("lcd_value", ""),
                unit_id=int(row.get("unit_id", "1")),
                raw_value=int(row["raw_value"]) if row.get("raw_value", "").strip() else None,
                address=int(row["address"]) if row.get("address", "").strip() else None,
                conditions=row.get("conditions", ""),
            ))
    return observations


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="DiagnosticSession JSON export")
    parser.add_argument("--lcd", type=Path, help="optional LCD observations CSV")
    parser.add_argument("--out-json", type=Path, default=Path("am3-report.json"))
    parser.add_argument("--out-csv", type=Path, default=Path("am3-raw.csv"))
    args = parser.parse_args(argv)

    payload = json.loads(args.session.read_text(encoding="utf-8"))
    # client=None: reporting/extraction path only, no Modbus client is created.
    session = session_from_json(payload, client=None)
    if args.lcd:
        for observation in load_lcd(args.lcd):
            session.record_lcd(observation)

    report = session.report()
    args.out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    args.out_csv.write_text(session.export_csv(), encoding="utf-8")
    print(f"AM3 report: {args.out_json} ({len(session.reads)} raw reads, "
          f"{len(session.lcd)} LCD observations)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
