import test from "node:test";
import assert from "node:assert/strict";
import { applyWsFrame, field, numeric, deriveStatus, buildDiagram } from "../src/telemetry.js";

const frameFixture = () => ({
  type: "live_data",
  data: { pv_total_power: { normalized_value: 200, unit: "W", quality: "valid" } },
  status: { source: "deye_modbus", connection_status: true },
});

const full = {
  source: "deye_modbus", timestamp: "2026-12-02T10:00:00Z", stale: false,
  connection_status: true, sequence: 3,
  categories: {
    battery: { soc: { normalized_value: 94 }, voltage: { normalized_value: 53.22 } },
    grid: { import_energy: { normalized_value: 20.4 } },
    pv: { total_power: { normalized_value: 500 } },
  },
};

test("ws frame updates only mapped fields and keeps previous values", () => {
  const merged = applyWsFrame(full, {
    type: "live_data", sequence: 4,
    data: {
      battery_soc: { normalized_value: 96, unit: "%", quality: "valid",
        timestamp: "2026-12-02T10:00:30Z", last_updated: "2026-12-02T10:00:30Z",
        origin: "active_poll", carried_over: false },
    },
    status: { connection_status: true, source: "deye_modbus", last_update: "2026-12-02T10:00:30Z",
      stale: false, inverter_id: "am3" },
  });
  assert.equal(field(merged, "battery.soc").normalized_value, 96);
  assert.equal(field(merged, "battery.voltage").normalized_value, 53.22);
  assert.equal(field(merged, "grid.import_energy").normalized_value, 20.4);
  assert.equal(merged.sequence, 4);
});

test("carried_over metadata is preserved per field", () => {
  const merged = applyWsFrame(full, {
    type: "live_data",
    data: { pv1_power: { normalized_value: 100, unit: "W", quality: "valid",
      last_updated: "2026-12-02T09:59:00Z", carried_over: true } },
    status: {},
  });
  assert.equal(merged.categories.pv.pv1_power.carried_over, true);
  assert.equal(merged.categories.pv.pv1_power.timestamp, "2026-12-02T09:59:00Z");
  assert.equal(merged.stale, false, "carried_over is not the same as stale");
});

test("numeric and diagram keep null as null", () => {
  assert.equal(numeric({ normalized_value: null }), null);
  assert.equal(numeric({ normalized_value: 0 }), 0);
  const d = buildDiagram(full);
  assert.equal(d.batteryPower, null);
  assert.equal(d.gridImportEnergy, 20.4);
});

test("late or duplicate frame does not overwrite newer state", () => {
  const newer = { ...full, sequence: 9 };
  const late = applyWsFrame(newer, { ...frameFixture(), sequence: 4 });
  assert.equal(late, newer);
  const duplicate = applyWsFrame(newer, { ...frameFixture(), sequence: 9 });
  assert.equal(duplicate.categories.pv.total_power.normalized_value, 200);
});

test("status distinguishes stale from offline", () => {
  const offline = deriveStatus({ stale: false, connection_status: false }, null, "open");
  assert.equal(offline.offline, true);
  const stale = deriveStatus({ stale: true, connection_status: true }, null, "open");
  assert.equal(stale.stale, true);
  assert.equal(stale.offline, false);
});
