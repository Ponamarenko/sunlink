import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Dashboard } from "../src/dashboard.js";
import { fieldStatus } from "../src/format.js";
import { applyWsFrame, flowState, field } from "../src/telemetry.js";
import { toCsv } from "../src/history.js";
import { ApiClient } from "../src/api.js";

function fakeRoot() {
  return { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
}

const restFull = {
  source: "deye_modbus", timestamp: "2026-12-03T10:00:00Z", stale: false,
  sequence: 3, connection_status: true,
  categories: {
    pv: { total_power: { normalized_value: 500, confidence: "calculated", quality: "valid", timestamp: "2026-12-03T10:00:00Z" } },
    battery: {
      soc: { normalized_value: 94, confidence: "corroborated", quality: "valid", timestamp: "2026-12-03T10:00:00Z" },
      voltage: { normalized_value: null, confidence: "corroborated", quality: "unavailable" },
    },
    grid: {
      voltage_l1: { normalized_value: 75.8, confidence: "model_compatible", quality: "valid", timestamp: "2026-12-03T10:00:00Z" },
      import_energy: { normalized_value: 0, confidence: "model_compatible", quality: "valid" },
    },
    load: { power: { normalized_value: null, quality: "unavailable" } },
  },
};

test("acceptance: REST snapshot renders metrics and tab switching", () => {
  const root = fakeRoot();
  const dashboard = new Dashboard(root, { baseUrl: "https://sunlink.pp.ua:9443" });
  dashboard.setState({ full: restFull, quality: { stale: false, cycles: 2 } });
  assert.match(root.innerHTML, /PV потужність/);
  assert.match(root.innerHTML, /SOC батареї/);
  dashboard.setState({ tab: "solar" });
  assert.match(root.innerHTML, /PV1 напруга/);
  dashboard.setState({ tab: "battery" });
  assert.match(root.innerHTML, /Заряд за добу/);
});

test("acceptance: null, zero, stale and carried over stay distinct", () => {
  assert.equal(fieldStatus(null).label, "Недоступно");
  assert.equal(fieldStatus({ normalized_value: 0, confidence: "corroborated" }).label, "Підтверджено");
  const carried = { normalized_value: 94, confidence: "corroborated", carried_over: true };
  assert.equal(fieldStatus(carried).label, "Оновлюється");
  assert.equal(fieldStatus({ normalized_value: 94, confidence: "corroborated" }, true).label, "Дані застаріли");
});

test("acceptance: grid voltage is never presented as confirmed", () => {
  const item = field(restFull, "grid.voltage_l1");
  assert.equal(fieldStatus(item, false, "grid.voltage_l1").label, "Перевіряється");
  const root = fakeRoot();
  const dashboard = new Dashboard(root, {});
  dashboard.setState({ full: restFull, tab: "grid" });
  assert.match(root.innerHTML, /Перевіряється/);
});

test("acceptance: incomplete WS frame does not erase REST data", () => {
  const merged = applyWsFrame(restFull, {
    type: "live_data", data: { battery_soc: { normalized_value: 96, quality: "valid" } },
    status: { connection_status: true },
  });
  assert.equal(field(merged, "battery.soc").normalized_value, 96);
  assert.equal(field(merged, "pv.total_power").normalized_value, 500);
  assert.equal(field(merged, "grid.import_energy").normalized_value, 0);
});

test("acceptance: stale and carried values never animate a flow", () => {
  const staleFull = { ...restFull, stale: true };
  assert.equal(flowState(staleFull, "pv", false).active, false);
  const carried = applyWsFrame(restFull, {
    type: "live_data",
    data: { pv_total_power: { normalized_value: 900, quality: "valid", carried_over: true } },
    status: {},
  });
  assert.equal(flowState(carried, "pv", false).active, false);
});

test("acceptance: offline/backend error shows a clear state", () => {
  const root = fakeRoot();
  const dashboard = new Dashboard(root, {});
  dashboard.setState({
    full: { ...restFull, connection_status: false },
    transport: { state: "unavailable" },
    error: "REST недоступний",
  });
  assert.match(root.innerHTML, /badge-bad/);
  assert.match(root.innerHTML, /REST недоступний/);
});

test("acceptance: WS close reports reconnect and stop clears it", () => {
  let socket;
  class FakeSocket {
    constructor() { socket = this; this.closed = false; }
    close() { this.closed = true; }
  }
  const states = [];
  const client = new ApiClient("https://sunlink.pp.ua:9443", { websocketImpl: FakeSocket });
  client.connect(() => {}, (state) => states.push(state.state));
  socket.onclose();
  assert.ok(states.includes("reconnecting"));
  assert.equal(client.socket, null);
  client.stop(); // clears the scheduled reconnect timer

  let second;
  class AnotherSocket { constructor() { second = this; } close() { this.closed = true; } }
  const another = new ApiClient("https://sunlink.pp.ua:9443", { websocketImpl: AnotherSocket });
  another.connect(() => {}, () => {});
  another.stop();
  assert.equal(second.closed, true);
});

test("acceptance: CSV and responsive/keyboard affordances exist", () => {
  const csv = toCsv({
    parameter: "pv_total_power", period: "24h",
    points: [
      { timestamp: "2026-12-03T10:00:00Z", value: 1, gap: false },
      { timestamp: "2026-12-03T10:05:00Z", value: null, gap: true },
    ],
  });
  assert.match(csv, /"2026-12-03T10:05:00Z".*,true,/);
  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.match(css, /@media \(max-width: 720px\)/);
  assert.match(css, /prefers-reduced-motion/);
});
