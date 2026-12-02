import test from "node:test";
import assert from "node:assert/strict";
import { formatNumber, fieldStatus, formatTimestamp } from "../src/format.js";

test("null is not rendered as zero", () => {
  assert.equal(formatNumber(null), "—");
  assert.equal(formatNumber(undefined), "—");
  assert.equal(formatNumber(0, 0), "0");
  assert.equal(formatNumber(12.34, 1), "12,3");
});

test("field status preserves freshness states", () => {
  assert.equal(fieldStatus(null).label, "Недоступно");
  assert.equal(fieldStatus({ normalized_value: 10, confidence: "corroborated" }).label, "Підтверджено");
  assert.equal(fieldStatus({ normalized_value: 10, confidence: "corroborated", carried_over: true }).label, "Оновлюється");
  assert.equal(fieldStatus({ normalized_value: 10, confidence: "corroborated" }, true).label, "Дані застаріли");
  assert.equal(fieldStatus({ normalized_value: 0, confidence: "model_compatible" }).label, "Сумісне з моделлю");
});

test("timestamp formatting is stable for invalid input", () => {
  assert.equal(formatTimestamp(null), "—");
  assert.equal(formatTimestamp("not-a-date"), "not-a-date");
});
