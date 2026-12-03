import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ApiClient } from "../src/api.js";
import { applyWsFrame, field } from "../src/telemetry.js";
import { buildSparkline, seriesSegments } from "../src/history.js";

const fixture = (name) => JSON.parse(
  readFileSync(new URL(`./fixtures/${name}`, import.meta.url), "utf8"),
);
const full = fixture("telemetry-full.json");
const quality = fixture("telemetry-quality.json");
const history = fixture("history-pv-24h.json");

test("REST /api/telemetry/full contract: real captured snapshot is accepted", () => {
  const required = ["source", "timestamp", "connection_status", "stale", "inverter_id", "categories", "sequence"];
  for (const key of required) assert.ok(key in full, key);
  assert.equal(Object.keys(full.categories).length, 10);
  const item = full.categories.pv.pv1_power;
  for (const key of ["raw_value", "normalized_value", "unit", "confidence", "quality",
    "address", "timestamp", "verification", "last_updated", "origin", "carried_over"]) {
    assert.ok(key in item, key);
  }
  assert.ok(field(full, "battery.soc").normalized_value !== undefined);
});

test("REST /api/telemetry/quality contract: diagnostics fields are present", () => {
  const required = ["source", "timestamp", "stale", "known_parameters", "available_parameters",
    "unavailable_parameters", "by_confidence", "categories", "active_registers",
    "extended_polling", "connection_status", "last_success", "last_error",
    "missed_cycles", "last_cycle_ms", "cycles", "failed_cycles", "error_count",
    "polling_state", "sequence"];
  for (const key of required) assert.ok(key in quality, key);
});

test("REST /api/history/series contract: gaps and timestamps are preserved", () => {
  const required = ["inverter_id", "parameter", "period", "start", "end",
    "interval_seconds", "unit", "count", "available_points", "missing_points", "points"];
  for (const key of required) assert.ok(key in history, key);
  assert.equal(history.parameter, "pv_total_power");
  assert.ok(history.points.length > 0);
  assert.ok(history.points.every((point) => typeof point.timestamp === "string"));
  assert.ok(history.points.some((point) => point.gap || point.value === null)
    || Number(history.missing_points) === 0);
  const segments = seriesSegments(history.points);
  const chart = buildSparkline(history.points);
  assert.ok(segments.length >= 1);
  assert.ok(chart.available);
  assert.ok(chart.paths.length <= segments.length);
});

test("WS snapshot uses the same measurement shape and sequence as REST", () => {
  // Frame data is derived from the captured REST fixture's real values, not invented.
  const item = (path) => field(full, path);
  const wsData = {
    battery_soc: item("battery.soc"),
    pv1_power: item("pv.pv1_power"),
    daily_grid_import: item("grid.import_energy"),
    pv_total_power: item("pv.total_power"),
  };
  const frame = {
    type: "live_data", sequence: full.sequence + 1,
    data: wsData,
    status: {
      connection_status: true, source: full.source,
      last_update: full.timestamp, stale: false,
      updated_fields: Object.keys(wsData), stale_fields: [],
    },
    timestamp: full.timestamp,
  };
  const merged = applyWsFrame(full, frame);
  assert.equal(merged.sequence, frame.sequence);
  assert.equal(field(merged, "battery.soc").normalized_value, item("battery.soc").normalized_value);
  assert.notEqual(field(merged, "grid.voltage_l1"), undefined);
  assert.equal(merged.stale, false);
});

test("HTTP errors expose FastAPI detail without leaking API key", async () => {
  const fetchImpl = async (url, options) => ({
    ok: false, status: 400,
    json: async () => ({ detail: "Invalid date format" }),
  });
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "SECRET" });
  await assert.rejects(() => client.getHistory("pv_total_power", "bad"), (error) => {
    assert.match(error.message, /HTTP 400/);
    assert.match(error.message, /Invalid date format/);
    assert.ok(!error.message.includes("SECRET"));
    return true;
  });
});

test("health contract and optional X-API-Key header", async () => {
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, headers: options.headers });
    return {
      ok: true,
      json: async () => ({
        status: "ok", read_only: true, source: "deye_modbus",
        connection_status: true, timestamp: "2026-12-03T10:00:00Z",
      }),
    };
  };
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "k" });
  const health = await client.getHealth();
  assert.equal(health.status, "ok");
  assert.equal(health.read_only, true);
  assert.equal(calls[0].url, "https://sunlink.pp.ua:9443/api/health");
  assert.equal(calls[0].headers["X-API-Key"], "k");
});

test("production build uses relative asset paths", () => {
  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  assert.match(html, /href="\.\/styles\.css"/);
  assert.match(html, /src="\.\/src\/main\.js"/);
  assert.ok(!html.includes("cdn."));
});

test("Stage 84 health contract: auth and CORS flags are accepted, no origin required", async () => {
  const { ApiClient } = await import("../src/api.js");
  const calls = [];
  const fetchImpl = async (url, options) => {
    calls.push({ url, headers: options.headers });
    return {
      ok: true,
      json: async () => ({
        status: "ok", read_only: true, source: "deye_modbus", connection_status: true,
        timestamp: "2026-12-03T10:00:00Z",
        auth_enabled: true, api_key_env: "SUNLINK_API_KEY", ws_ticket_ttl_seconds: 30,
        cors_origins_count: 1, cors_env: "SUNLINK_CORS_ORIGINS",
      }),
    };
  };
  const client = new ApiClient("https://sunlink.pp.ua:9443", { fetchImpl, apiKey: "k" });
  const health = await client.getHealth();
  assert.equal(health.auth_enabled, true);
  assert.equal(health.cors_origins_count, 1);
  // The client never sends an Origin header itself and never puts the key in the URL.
  assert.equal(calls[0].headers.Origin, undefined);
  const parsed = new URL(calls[0].url);
  assert.equal(parsed.search, "");
  assert.equal(parsed.username, "");
  assert.equal(parsed.password, "");
  assert.ok(!JSON.stringify(health).includes("web.example"));
});
