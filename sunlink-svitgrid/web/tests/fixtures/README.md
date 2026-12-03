# Contract fixtures

These JSON files are **read-only captures** of already existing SunLink backend responses, saved during earlier stages (Stage 67/77). No new production API call was made for Stage 82, and no negative/load test was sent to production.

- `telemetry-full.json` — `/api/telemetry/full`
- `telemetry-quality.json` — `/api/telemetry/quality`
- `history-pv-24h.json` — `/api/history/series?parameter=pv_total_power&period=24h`

They contain telemetry values only, no credentials or `.env` data. They are used by contract tests to verify that the web client accepts the real backend shapes.
