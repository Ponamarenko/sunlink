import test from "node:test";
import assert from "node:assert/strict";
import {
  PARAMETER_GROUPS, GROUP_LABELS, STATUS_LABELS, catalogRows, filterRows,
  groupOf, statusOf, labelOf, unitOf, availableOf, isUnverifiedField,
} from "../src/parameters.js";
import { readFileSync } from "node:fs";

const full = {
  stale: false,
  categories: {
    pv: {
      pv1_power: { normalized_value: 211, unit: "W", quality: "valid", confidence: "physically_verified", origin: "extended_poll", timestamp: "2026-12-04T09:00:00Z" },
      pv2_voltage: { normalized_value: null, unit: "V", quality: "unavailable", origin: "extended_poll" },
    },
    battery: { soc: { normalized_value: 93, unit: "%", quality: "valid", confidence: "corroborated", origin: "active_poll", carried_over: false } },
    grid: { voltage_l1: { normalized_value: 75.8, unit: "V", quality: "valid", confidence: "model_compatible", origin: "extended_poll" } },
    inverter: { dc_temperature: { normalized_value: 41, unit: "°C", quality: "valid", confidence: "model_compatible", origin: "extended_poll" } },
    energy: { daily_generation: { normalized_value: 0.4, unit: "kWh", quality: "valid", confidence: "model_compatible", origin: "extended_poll" } },
  },
};

test("Stage 91: shared catalog has exactly 9 logical groups", () => {
  assert.equal(PARAMETER_GROUPS.length, 9);
  assert.deepEqual(PARAMETER_GROUPS.map(([k]) => k), ["inverter", "solar", "battery", "grid", "load", "energy", "temperature", "status", "system"]);
  assert.equal(GROUP_LABELS.battery, "Батарея");
});

test("Stage 91: Web and Android use the same grouping", () => {
  const kotlin = readFileSync(new URL("../../app/src/main/java/com/sunlink/svitgrid/ui/redesign/ParameterCatalog.kt", import.meta.url), "utf8");
  for (const key of PARAMETER_GROUPS.map(([k]) => k)) assert.match(kotlin, new RegExp(`"${key}"`));
  for (const [key, label] of Object.entries(STATUS_LABELS)) assert.ok(kotlin.includes(label), `missing Android status label ${key}: ${label}`);
});

test("Stage 91: catalog rows include unavailable values but never as zero", () => {
  const rows = catalogRows(full);
  assert.equal(rows.length, 6);
  const pv2 = rows.find((r) => r.path === "pv.pv2_voltage");
  assert.equal(pv2.available, false);
  assert.equal(pv2.status.label, STATUS_LABELS.unavailable);
  assert.equal(rows.find((r) => r.path === "grid.voltage_l1").status.label, STATUS_LABELS.unverified);
  assert.equal(rows.find((r) => r.path === "battery.soc").status.label, STATUS_LABELS.verified);
  assert.equal(rows.find((r) => r.path === "inverter.dc_temperature").group, "temperature");
});

test("Stage 91: search and group filtering work together", () => {
  const rows = catalogRows(full);
  assert.equal(filterRows(rows, "soc", "battery").length, 1);
  assert.equal(filterRows(rows, "pv1", "solar").length, 1);
  assert.equal(filterRows(rows, "temperature", "inverter").length, 0); // grouped under temperature
  assert.equal(filterRows(rows, "temperature", "temperature").length, 1);
  assert.equal(filterRows(rows, "", "all").length, 6);
});

test("Stage 91: units and unverified flags are honest", () => {
  assert.equal(unitOf({ unit: "W" }), "W");
  assert.equal(unitOf({}), "");
  assert.equal(availableOf({ normalized_value: 0, quality: "valid" }), true);
  assert.equal(availableOf({ normalized_value: null }), false);
  assert.equal(isUnverifiedField("grid", "voltage_l1"), true);
  assert.equal(statusOf(null, false, "pv", "pv1_power").label, STATUS_LABELS.unavailable);
  assert.match(labelOf("pv", "pv1_power"), /PV1/);
});
