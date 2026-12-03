import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { flowState, FLOW_EVIDENCE } from "../src/telemetry.js";

const item = (value, extra = {}) => ({
  normalized_value: value, unit: "W", confidence: "physically_verified",
  quality: "valid", timestamp: "2026-12-03T10:00:00Z", carried_over: false, ...extra,
});
const fullWith = (value, extra = {}) => ({
  stale: false, connection_status: true, sequence: 5,
  categories: { pv: { total_power: item(value, extra) } },
});

test("only PV direction is confirmed by physically verified power", () => {
  assert.equal(FLOW_EVIDENCE.pv.direction, "to_hub");
  const state = flowState(fullWith(1461), "pv", false);
  assert.equal(state.active, true);
  assert.equal(state.direction, "to_hub");
  assert.equal(state.label, "PV → інвертор");
});

test("zero, null, stale and carried over values never show an active flow", () => {
  for (const [value, extra, stale] of [
    [0, {}, false],
    [null, {}, false],
    [500, { carried_over: true }, false],
    [500, { quality: "stale" }, false],
    [500, {}, true],
  ]) {
    const state = flowState(fullWith(value, extra), "pv", stale);
    assert.equal(state.active, false);
    assert.equal(state.direction, null);
    assert.notEqual(state.label, "PV → інвертор");
  }
});

test("grid, load and battery directions stay undefined even with positive values", () => {
  const full = {
    stale: false,
    categories: {
      grid: { power: item(250) },
      load: { power: item(850) },
      battery: { power: item(120) },
    },
  };
  for (const kind of ["grid", "load", "battery"]) {
    const state = flowState(full, kind, false);
    assert.equal(state.active, false, kind);
    assert.equal(state.direction, null, kind);
    assert.equal(state.label, "Напрямок не підтверджено", kind);
    assert.match(state.reason, /не підтверджено|конфлікт/i, kind);
  }
});

test("reduced-motion is respected and direction is also textual", () => {
  const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");
  assert.match(css, /@media \(prefers-reduced-motion: reduce\)/);
  assert.match(css, /\.flow-active \{ animation: none/);
  const dashboard = readFileSync(new URL("../src/dashboard.js", import.meta.url), "utf8");
  assert.match(dashboard, /flow-caption/);
});
