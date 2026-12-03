import test from "node:test";
import assert from "node:assert/strict";
import {
  seriesSegments, buildSparkline, HISTORY_PARAMETERS, historySummary,
} from "../src/history.js";

const points = [
  { timestamp: "t1", value: 1, gap: false },
  { timestamp: "t2", value: 2, gap: false },
  { timestamp: "t3", value: null, gap: true },
  { timestamp: "t4", value: 4, gap: false },
  { timestamp: "t5", value: 5, gap: false },
];

test("gaps split the line into separate segments", () => {
  const segments = seriesSegments(points);
  assert.equal(segments.length, 2);
  assert.deepEqual(segments[0].map((p) => p.value), [1, 2]);
  assert.deepEqual(segments[1].map((p) => p.value), [4, 5]);
});

test("sparkline never draws a segment across a gap", () => {
  const chart = buildSparkline(points, 600, 160);
  assert.equal(chart.paths.length, 2);
  assert.equal((chart.paths[0].match(/L/g) || []).length, 1);
  assert.equal((chart.paths[1].match(/L/g) || []).length, 1);
  assert.ok(!chart.paths[0].includes("L 4"));
  assert.equal(chart.dots.length, 4);
});

test("empty history is explicitly unavailable", () => {
  const chart = buildSparkline([]);
  assert.equal(chart.available, false);
  assert.equal(chart.paths.length, 0);
});

test("history selector contains only parameters with real points", () => {
  const ids = HISTORY_PARAMETERS.map((p) => p.id);
  assert.ok(ids.includes("pv_total_power"));
  assert.ok(ids.includes("battery_soc"));
  assert.ok(!ids.includes("load_power")); // API returns 0 available points
});

test("history summary distinguishes empty series from gaps", () => {
  assert.equal(historySummary(null), "Історія недоступна");
  assert.match(historySummary({ available_points: 0, points: [] }), /немає підтверджених точок/);
  assert.match(historySummary({ available_points: 2, points: [{ value: 1, gap: false }] }), /доступно 2 точок/);
});
